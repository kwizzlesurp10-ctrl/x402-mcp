"""MCP `x402.policy_check` — unpaid PaymentRequired and paid path (mocked settle)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from mcp.types import CallToolResult
from x402.http import (
    HTTPFacilitatorClient,
    decode_payment_required_header,
    encode_payment_required_header,
)
from x402.mcp.constants import MCP_PAYMENT_META_KEY
from x402.schemas import PaymentRequired, PaymentRequirements
from x402.schemas.responses import SettleResponse, VerifyResponse

from app import challenge_cache, commerce, mcp_x402_payment, policy_check, x402_services
from app.commerce_payment import clear_commerce_challenges
from app.config import settings


def _merchant_inspected_header() -> str:
    req = PaymentRequirements(
        scheme="exact",
        network="eip155:84532",
        pay_to="0x2222222222222222222222222222222222222222",
        asset="0x036CbD53842c5426634e7929541eC2318f3dCF7e",
        amount="5000",
        max_timeout_seconds=300,
        extra={},
    )
    return encode_payment_required_header(
        PaymentRequired(x402_version=2, accepts=[req], error="inspected")
    )


def _payment_ctx(payment: dict[str, Any]) -> SimpleNamespace:
    meta = SimpleNamespace(model_extra={MCP_PAYMENT_META_KEY: payment})
    request_context = SimpleNamespace(meta=meta)
    return SimpleNamespace(request_context=request_context)


@pytest.fixture
def policy_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "policy_check_enabled", True)
    monkeypatch.setattr(settings, "revenue_network", "eip155:84532")
    monkeypatch.setattr(settings, "x402_default_network", "eip155:84532")
    monkeypatch.setattr(settings, "cdp_api_key_id", None)
    monkeypatch.setattr(settings, "cdp_api_key_secret", None)
    assert settings.x402_pay_to_address
    challenge_cache.clear()
    clear_commerce_challenges()
    yield
    challenge_cache.clear()
    clear_commerce_challenges()


@pytest.mark.asyncio
async def test_policy_check_mcp_feature_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "policy_check_enabled", False)
    from app import mcp_server

    out = await mcp_server.policy_check_tool(
        payment_required_header=_merchant_inspected_header(),
        policy="{}",
        request_digest=None,
        idempotency_key=None,
        agent_id="a",
        ctx=None,
    )
    assert isinstance(out, CallToolResult)
    assert out.isError
    payload = out.content[0].text if out.content else ""
    assert "feature_disabled" in payload


@pytest.mark.asyncio
async def test_policy_check_mcp_unpaid_is_payment_required(policy_on: None) -> None:
    from app import mcp_server

    out = await mcp_server.policy_check_tool(
        payment_required_header=_merchant_inspected_header(),
        policy="{}",
        request_digest=None,
        idempotency_key=None,
        agent_id="mcp-pc-unpaid",
        ctx=None,
    )
    assert isinstance(out, CallToolResult)
    assert out.isError
    assert out.structuredContent
    assert out.structuredContent.get("x402Version") == 2


@pytest.mark.asyncio
async def test_policy_check_mcp_paid_success_mocked_settle(
    policy_on: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import mcp_server
    from app.commerce_payment import clear_commerce_challenges

    clear_commerce_challenges()
    policy_check.clear_idempotency_test()

    built = x402_services.build_policy_check_mcp_requirements("mcp-pc-paid")
    pr = decode_payment_required_header(built["payment_required_header"])
    accept = pr.accepts[0]
    payment = {
        "x402Version": 2,
        "payload": {"signature": "0xsig", "authorization": {}},
        "accepted": accept.model_dump(by_alias=True, exclude_none=True),
    }
    ctx = _payment_ctx(payment)

    async def fake_verify_pc(_payment: dict[str, Any], _challenge: Any) -> dict[str, Any]:
        return {
            "is_valid": True,
            "payment_signature": "mcp-test-sig",
        }

    settle_calls: list[int] = []

    async def fake_settle_only(_sig: str, _hdr: str) -> dict[str, Any]:
        settle_calls.append(1)
        return {
            "is_valid": True,
            "payment_settled": True,
            "settlement": {
                "success": True,
                "transaction": "0xmcp123",
                "payer": "0xpayer00000000000000000000000000000001",
            },
        }

    monkeypatch.setattr(mcp_x402_payment, "verify_policy_check_mcp_payment", fake_verify_pc)
    monkeypatch.setattr(policy_check, "settle_payment_only", fake_settle_only)
    monkeypatch.setattr(policy_check, "payment_proof_fingerprint", lambda s, h: ("mcp-proof-fp", None))
    monkeypatch.setattr(
        policy_check,
        "payer_fingerprint_from_decoded_proof",
        lambda s, h: "mcp-payer-fp",
    )
    store = commerce.InMemoryQuotaStore()
    monkeypatch.setattr(mcp_server, "quota_store", store)

    raw = await mcp_server.policy_check_tool(
        payment_required_header=_merchant_inspected_header(),
        policy='{"allowed_networks":["eip155:84532"],"max_amount_atomic":"10000000"}',
        request_digest=None,
        idempotency_key=None,
        agent_id="mcp-pc-paid",
        ctx=ctx,
    )
    if isinstance(raw, CallToolResult):
        outer = json.loads(raw.content[0].text)
    else:
        outer = json.loads(raw)
    assert outer.get("data", {}).get("verdict") == "pass"
    assert outer.get("data", {}).get("own_service_settlement", {}).get("transaction") == "0xmcp123"
    assert len(settle_calls) == 1

    raw2 = await mcp_server.policy_check_tool(
        payment_required_header=_merchant_inspected_header(),
        policy='{"allowed_networks":["eip155:84532"],"max_amount_atomic":"10000000"}',
        request_digest=None,
        idempotency_key=None,
        agent_id="mcp-pc-paid",
        ctx=ctx,
    )
    outer2 = json.loads(raw2.content[0].text) if isinstance(raw2, CallToolResult) else json.loads(raw2)
    assert outer2.get("data") == outer.get("data")
    assert len(settle_calls) == 1


@pytest.mark.asyncio
async def test_policy_check_mcp_cdp_network_unification_offline(
    monkeypatch: pytest.MonkeyPatch,
    mock_x402_backend: dict[str, str] | None,
) -> None:
    """When CDP creds are active and REVENUE_NETWORK is unset, challenge + validation + ledger agree on eip155:8453."""
    from app import mcp_server
    from app.swarm import ledger_writer

    monkeypatch.setattr(settings, "policy_check_enabled", True)
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(settings, "revenue_network", None)
    monkeypatch.setattr(settings, "x402_default_network", "eip155:84532")
    monkeypatch.setattr(settings, "cdp_api_key_id", "test-key")
    monkeypatch.setattr(settings, "cdp_api_key_secret", "test-secret")
    monkeypatch.setattr(settings, "cdp_networks", "eip155:8453")
    assert settings.x402_pay_to_address

    facilitator_url = (
        mock_x402_backend["facilitator_url"]
        if mock_x402_backend
        else settings.x402_facilitator_url
    )
    monkeypatch.setattr(
        x402_services,
        "_facilitator_client",
        lambda _net=None: HTTPFacilitatorClient({"url": facilitator_url}),
    )

    challenge_cache.clear()
    clear_commerce_challenges()
    policy_check.clear_idempotency_test()
    x402_services.clear_resource_servers_for_test()

    try:
        built = x402_services.build_policy_check_mcp_requirements("mcp-pc-cdp-regression")
        pr = decode_payment_required_header(built["payment_required_header"])
        assert len(pr.accepts) == 1
        accept = pr.accepts[0]
        assert accept.network == "eip155:8453"

        payment = {
            "x402Version": 2,
            "payload": {"signature": "0xsig", "authorization": {}},
            "accepted": accept.model_dump(by_alias=True, exclude_none=True),
        }
        ctx = _payment_ctx(payment)

        server = x402_services._resource_server("eip155:8453")
        settle_calls: list[int] = []

        async def fake_verify(_payload: Any, _requirements: Any) -> VerifyResponse:
            return VerifyResponse(is_valid=True)

        async def fake_settle(_payload: Any, _requirements: Any) -> SettleResponse:
            settle_calls.append(1)
            return SettleResponse(
                success=True,
                transaction="0xcdpregression",
                network="eip155:8453",
                payer="0xpayer00000000000000000000000000000009",
            )

        monkeypatch.setattr(server, "verify_payment", fake_verify)
        monkeypatch.setattr(server, "settle_payment", fake_settle)

        recorded_revenue: list[dict[str, Any]] = []
        monkeypatch.setattr(
            ledger_writer,
            "record_revenue",
            lambda **kwargs: recorded_revenue.append(kwargs) or kwargs,
        )

        store = commerce.InMemoryQuotaStore()
        monkeypatch.setattr(mcp_server, "quota_store", store)
        monkeypatch.setattr(x402_services, "quota_store", store)

        raw = await mcp_server.policy_check_tool(
            payment_required_header=_merchant_inspected_header(),
            policy='{"allowed_networks":["eip155:84532"],"max_amount_atomic":"10000000"}',
            request_digest=None,
            idempotency_key=None,
            agent_id="mcp-pc-cdp-regression",
            ctx=ctx,
        )
        assert isinstance(raw, CallToolResult)
        assert not raw.isError, raw.content[0].text if raw.content else ""
        outer = json.loads(raw.content[0].text)
        assert outer.get("data", {}).get("verdict") == "pass"
        assert (
            outer.get("data", {})
            .get("own_service_settlement", {})
            .get("transaction")
            == "0xcdpregression"
        )
        assert len(settle_calls) == 1
        assert len(recorded_revenue) == 1
        assert recorded_revenue[0]["network"] == "eip155:8453"
    finally:
        challenge_cache.clear()
        clear_commerce_challenges()
        policy_check.clear_idempotency_test()
        x402_services.clear_resource_servers_for_test()
