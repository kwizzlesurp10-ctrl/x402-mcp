"""Regression tests for P1-01 (MailRail receipt), P1-02 (finality-check CORS), and P1-03 (/pulse/publish CORS)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import discovery_cors, main, mailrail, x402_services
from app.config import settings


# ---------------------------------------------------------------------------
# P1-01: MailRail settlement receipt kwarg + atomic unit scaling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mailrail_settlement_receipt_scales_atomic_amount_without_typeerror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_file = tmp_path / "mailrail.jsonl"
    monkeypatch.setattr(mailrail, "MAILRAIL_LEDGER_FILE", ledger_file)
    monkeypatch.setattr(settings, "mailrail_admin_recipient", "ops@x402.test")
    monkeypatch.setattr(settings, "mailrail_provider", "mock")
    mailrail._SEEN_KEYS.clear()

    payload = SimpleNamespace(address="0x1111111111111111111111111111111111111111")
    requirements = SimpleNamespace(
        network="eip155:8453",
        asset="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        amount="10000",
        description="Minneapolis rental compliance",
    )
    settlement = {
        "success": True,
        "transaction": "0x" + "ab" * 32,
        "payer": "0x2222222222222222222222222222222222222222",
        "amount": "10000",
        "network": "eip155:8453",
    }

    await x402_services._mailrail_settlement_receipt(
        payload, requirements, settlement, SimpleNamespace(transaction=settlement["transaction"])
    )

    assert ledger_file.exists(), "MailRail receipt was silently dropped (check TypeError)"
    records = [json.loads(line) for line in ledger_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1
    rec = records[0]
    assert rec["to"] == "ops@x402.test"
    assert "$0.01 USDC" in rec["subject"]
    assert "10000" not in rec["subject"]
    assert "10000" not in rec["body"]
    assert rec["metadata"]["kind"] == "settlement-receipt"


@pytest.mark.asyncio
async def test_mailrail_settlement_receipt_falls_back_to_requirements_amount(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_file = tmp_path / "mailrail.jsonl"
    monkeypatch.setattr(mailrail, "MAILRAIL_LEDGER_FILE", ledger_file)
    monkeypatch.setattr(settings, "mailrail_admin_recipient", None)
    monkeypatch.setattr(settings, "contact_email", "fallback@x402.test")
    monkeypatch.setattr(settings, "mailrail_provider", "mock")
    mailrail._SEEN_KEYS.clear()

    payload = SimpleNamespace(address="0x1111111111111111111111111111111111111111")
    requirements = SimpleNamespace(
        network="eip155:8453",
        asset="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        amount=50000,  # integer atomic units ($0.05)
        description="Base Network Pulse",
    )
    settlement = {
        "success": True,
        "txHash": "0x" + "cd" * 32,
        "payer": "0x3333333333333333333333333333333333333333",
        # CDP SettleResponse frequently omits amount; requirements.amount must be used
    }

    await x402_services._mailrail_settlement_receipt(
        payload, requirements, settlement, SimpleNamespace(transaction=settlement["txHash"])
    )

    records = [json.loads(line) for line in ledger_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1
    rec = records[0]
    assert rec["to"] == "fallback@x402.test"
    assert "$0.05 USDC" in rec["subject"]
    assert "50000" not in rec["subject"]


@pytest.mark.asyncio
async def test_facilitator_settle_dispatches_scaled_mailrail_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_file = tmp_path / "mailrail.jsonl"
    monkeypatch.setattr(mailrail, "MAILRAIL_LEDGER_FILE", ledger_file)
    monkeypatch.setattr(settings, "mailrail_admin_recipient", "ops@x402.test")
    monkeypatch.setattr(settings, "mailrail_provider", "mock")
    mailrail._SEEN_KEYS.clear()

    tx_hash = "0x" + "ef" * 32
    fake_payload = SimpleNamespace(address="0x4444444444444444444444444444444444444444")
    fake_requirements = SimpleNamespace(
        network="eip155:8453",
        asset="0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        amount="10000",
        description="Facilitator settle test",
    )

    class _FakeServer:
        async def verify_payment(self, _p, _r):
            return SimpleNamespace(is_valid=True, invalid_reason=None)

        async def settle_payment(self, _p, _r):
            return SimpleNamespace(
                transaction=tx_hash,
                model_dump=lambda: {
                    "success": True,
                    "transaction": tx_hash,
                    "payer": "0x4444444444444444444444444444444444444444",
                    "amount": "10000",
                    "network": "eip155:8453",
                },
            )

    monkeypatch.setattr(
        x402_services, "_parse_facilitator_input", lambda _d: (fake_payload, fake_requirements)
    )
    monkeypatch.setattr(x402_services, "_resource_server", lambda _net: _FakeServer())

    res = await x402_services.facilitator_settle({"dummy": True})
    assert res["success"] is True
    assert res["txHash"] == tx_hash

    records = [json.loads(line) for line in ledger_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1
    assert "$0.01 USDC" in records[0]["subject"]
    assert "10000" not in records[0]["subject"]


# ---------------------------------------------------------------------------
# P1-02: /base/finality-check 402 includes public discovery CORS headers
# ---------------------------------------------------------------------------


def test_finality_check_402_includes_discovery_cors_and_exposed_headers() -> None:
    client = TestClient(main.app)
    resp = client.get("/base/finality-check", headers={"Origin": "https://x402scan.com"})
    assert resp.status_code == 402
    assert resp.headers.get("payment-required")
    assert resp.headers.get("access-control-allow-origin") == "*"
    exposed = {
        h.strip().upper()
        for h in (resp.headers.get("access-control-expose-headers") or "").split(",")
        if h.strip()
    }
    assert "PAYMENT-REQUIRED" in exposed
    assert "PAYMENT-RESPONSE" in exposed


def test_finality_check_preflight_options_returns_204_with_cors() -> None:
    client = TestClient(main.app)
    resp = client.options(
        "/base/finality-check",
        headers={
            "Origin": "https://x402scan.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 204
    assert resp.headers.get("access-control-allow-origin") == "*"
    assert "PAYMENT-REQUIRED" in (resp.headers.get("access-control-expose-headers") or "")


def test_discovery_cors_wraps_outside_payment_middleware() -> None:
    names = [mw.cls.__name__ for mw in main.app.user_middleware]
    assert "DiscoveryCorsMiddleware" in names
    assert "CORSMiddleware" in names
    if "_InstrumentedPaymentMiddleware" in names:
        assert names.index("DiscoveryCorsMiddleware") < names.index("_InstrumentedPaymentMiddleware")
        assert names.index("CORSMiddleware") < names.index("_InstrumentedPaymentMiddleware")


# ---------------------------------------------------------------------------
# P1-03: /pulse/publish does not inherit /pulse public discovery ACAO: *
# ---------------------------------------------------------------------------


def test_pulse_publish_not_public_discovery_path() -> None:
    assert discovery_cors.is_public_discovery_path("/pulse") is True
    assert discovery_cors.is_public_discovery_path("/pulse/publish") is False


def test_pulse_publish_preflight_rejects_untrusted_origin() -> None:
    client = TestClient(main.app)
    resp = client.options(
        "/pulse/publish",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code == 400
    assert "access-control-allow-origin" not in {k.lower() for k in resp.headers}


def test_pulse_get_preflight_still_allows_public_discovery() -> None:
    client = TestClient(main.app)
    resp = client.options(
        "/pulse",
        headers={
            "Origin": "https://x402scan.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 204
    assert resp.headers.get("access-control-allow-origin") == "*"


# ---------------------------------------------------------------------------
# mailrail.py hardening: non-blocking async, retry on failure, bounded dedup,
# and unambiguous bare-int atomic scaling
# ---------------------------------------------------------------------------


def test_format_settlement_receipt_treats_bare_int_as_atomic_not_dollars() -> None:
    subject, body = mailrail.format_settlement_receipt(
        payer="0xabc",
        amount=10000,
        resource="/mn/property-check",
        tx_hash="0x123",
    )
    assert "$0.01 USDC" in subject
    assert "10000" not in subject
    assert "10000" not in body

    float_subject, _ = mailrail.format_settlement_receipt(
        payer="0xabc",
        amount=0.01,
        resource="/mn/property-check",
    )
    assert "$0.0100 USDC" in float_subject

    nan_subject, _ = mailrail.format_settlement_receipt(
        payer="0xabc",
        amount=float("nan"),
        resource="/mn/property-check",
    )
    neg_subject, _ = mailrail.format_settlement_receipt(
        payer="0xabc",
        amount=-0.5,
        resource="/mn/property-check",
    )
    assert "$n/a USDC" in nan_subject
    assert "$n/a USDC" in neg_subject


def test_dispatch_failed_is_not_permanently_deduplicated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_file = tmp_path / "mailrail.jsonl"
    monkeypatch.setattr(mailrail, "MAILRAIL_LEDGER_FILE", ledger_file)
    monkeypatch.setattr(settings, "mailrail_enabled", True)
    monkeypatch.setattr(settings, "mailrail_provider", "resend")
    monkeypatch.setattr(settings, "mailrail_api_key", "re_test_key")
    mailrail._SEEN_KEYS.clear()

    statuses = [502, 200]

    class _Resp:
        def __init__(self, code: int) -> None:
            self.status_code = code

    import httpx

    monkeypatch.setattr(httpx, "post", lambda *_a, **_k: _Resp(statuses.pop(0)))

    first = mailrail.send_agent_mail(
        "ops@x402.test", "Receipt", "body", event_id="evt_transient_502"
    )
    assert first["status"] == "dispatch_failed"
    assert first["delivered"] is False
    assert "evt_transient_502" not in mailrail._SEEN_KEYS

    retry = mailrail.send_agent_mail(
        "ops@x402.test", "Receipt", "body", event_id="evt_transient_502"
    )
    assert retry["status"] == "sent"
    assert retry["delivered"] is True
    assert "evt_transient_502" in mailrail._SEEN_KEYS

    dup = mailrail.send_agent_mail(
        "ops@x402.test", "Receipt", "body", event_id="evt_transient_502"
    )
    assert dup["status"] == "deduplicated"


def test_bounded_seen_keys_evicts_oldest_entries() -> None:
    seen = mailrail._BoundedSeenKeys(maxsize=3)
    seen.add("k1")
    seen.add("k2")
    seen.add("k3")
    seen.add("k4")
    assert len(seen) == 3
    assert "k1" not in seen
    assert {"k2", "k3", "k4"} == set(seen)
    seen.clear()
    assert len(seen) == 0


@pytest.mark.asyncio
async def test_send_agent_mail_async_does_not_block_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import threading
    import time

    ledger_file = tmp_path / "mailrail.jsonl"
    monkeypatch.setattr(mailrail, "MAILRAIL_LEDGER_FILE", ledger_file)
    monkeypatch.setattr(settings, "mailrail_enabled", True)
    monkeypatch.setattr(settings, "mailrail_provider", "resend")
    monkeypatch.setattr(settings, "mailrail_api_key", "re_test_key")
    mailrail._SEEN_KEYS.clear()

    loop_thread = threading.get_ident()
    worker_threads: list[int] = []

    class _Resp:
        status_code = 200

    def slow_post(*_a, **_k):
        worker_threads.append(threading.get_ident())
        time.sleep(0.05)
        return _Resp()

    import httpx

    monkeypatch.setattr(httpx, "post", slow_post)

    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        for _ in range(3):
            await asyncio.sleep(0.01)
            ticks += 1

    res, _ = await asyncio.gather(
        mailrail.send_agent_mail_async(
            "ops@x402.test", "Async test", "hello", event_id="evt_async_nonblock"
        ),
        ticker(),
    )
    assert res["status"] == "sent"
    assert res["delivered"] is True
    assert worker_threads and worker_threads[0] != loop_thread
    assert ticks == 3
