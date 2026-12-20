"""Regression tests for SealKeeper A2A skill checks, MCP server version, and wallet proofs."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.a2a_rpc import META_REQUIRED, META_STATUS, clear_task_store
from app.config import settings
from app.main import app
from app.mcp_server import MCP_SERVER_VERSION

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_tasks() -> None:
    clear_task_store()
    yield
    clear_task_store()


def test_sealkeeper_all_agent_card_skill_examples_answer_without_error(monkeypatch) -> None:
    """Every skill's examples[0] from /.well-known/agent-card.json must answer POST /a2a."""
    monkeypatch.setattr(
        settings,
        "x402_pay_to_address",
        "0x0d25A44f74868eCE53B305C97139CF4B62963410",
    )

    # Mock municipal sample upstream so the test is hermetic and fast.
    from app.city_compliance import registry

    async def _fake_check(addr: str) -> dict:
        return {"address": addr, "compliance_verdict": "clean", "ok": True}

    for code in registry.CITIES:
        mod = registry.get_city(code)
        monkeypatch.setattr(mod, "check_property", _fake_check)

    card = client.get("/.well-known/agent-card.json").json()
    skills = card["skills"]
    assert len(skills) >= 24

    for idx, skill in enumerate(skills):
        example = (skill.get("examples") or ["What can you do?"])[0]
        resp = client.post(
            "/a2a",
            headers={"User-Agent": "SealKeeperBot/1.0 (+https://sealkeeper.run/checks)"},
            json={
                "jsonrpc": "2.0",
                "id": f"sk-{idx}",
                "method": "message/send",
                "params": {
                    "message": {
                        "messageId": f"msg-{idx}",
                        "role": "user",
                        "parts": [{"kind": "text", "text": example}],
                    }
                },
            },
        )
        assert resp.status_code == 200, f"skill={skill['id']} failed HTTP"
        body = resp.json()
        assert "error" not in body, f"skill={skill['id']} example={example!r} returned error={body.get('error')}"
        result = body["result"]
        assert result["kind"] == "task"
        state = result["status"]["state"]
        assert state in {"completed", "input-required"}, (
            f"skill={skill['id']} example={example!r} unexpected state={state}: {result}"
        )
        if state == "input-required":
            meta = result["status"]["message"]["metadata"]
            assert meta[META_STATUS] == "payment-required"
            assert meta[META_REQUIRED]["x402Version"] == 2
        else:
            assert result["status"]["message"]["parts"][0]["text"]
            assert result.get("artifacts")


def test_sealkeeper_what_can_you_do_and_a2a_v02_tasks_send() -> None:
    """Plain 'What can you do?' and A2A v0.2 tasks/send + type:'text' both complete cleanly."""
    resp = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": "v02-1",
            "method": "tasks/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"type": "text", "text": "What can you do?"}],
                }
            },
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "error" not in body
    assert body["result"]["status"]["state"] == "completed"
    assert "A2A skills" in body["result"]["status"]["message"]["parts"][0]["text"]


def test_a2a_empty_message_still_rejects_without_skill_id() -> None:
    resp = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": "empty-1",
            "method": "message/send",
            "params": {"message": {"role": "user", "parts": []}},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"]["code"] == -32602


def test_a2a_explicit_invalid_finality_hash_still_fails_validation(monkeypatch) -> None:
    monkeypatch.setattr(
        settings,
        "x402_pay_to_address",
        "0x0d25A44f74868eCE53B305C97139CF4B62963410",
    )
    resp = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": "fin-bad",
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [],
                    "metadata": {"skillId": "base-finality-check", "input": {"tx": "0x123"}},
                }
            },
        },
    )
    assert resp.status_code == 200
    assert resp.json()["result"]["status"]["state"] == "failed"


def test_mcp_initialize_reports_explicit_server_version() -> None:
    with TestClient(app) as mcp_client:
        for path in ("/mcp", "/mcp/mcp"):
            resp = mcp_client.post(
                path,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "sealkeeper-test", "version": "1.0"},
                    },
                },
            )
            assert resp.status_code == 200, path
            info = resp.json()["result"]["serverInfo"]
            assert info["name"] == "x402-micropayments"
            assert info["version"] == MCP_SERVER_VERSION


def test_well_known_x402_exposes_ownership_proofs_when_configured(monkeypatch) -> None:
    fake_sig = "0x" + ("ab" * 65)
    monkeypatch.setattr(settings, "ownership_proofs", fake_sig)
    doc = client.get("/.well-known/x402").json()
    assert doc["ownershipProofs"] == [fake_sig]
