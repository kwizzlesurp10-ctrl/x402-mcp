"""Tests for active A2A agent card discovery and resolution."""
from __future__ import annotations

import time

import pytest

from app.a2a_discovery import (
    A2A_X402_URI,
    AP2_URI,
    _redirect_target,
    normalize_target_urls,
    parse_agent_card,
    resolve_agent_card,
)
from app.ssrf_guard import validate_probe_url


def test_redirect_target_rejects_private_location() -> None:
    with pytest.raises(ValueError):
        _redirect_target("https://example.com/card.json", "http://127.0.0.1/secret.json")


def test_ssrf_blocking_on_a2a_targets() -> None:
    with pytest.raises(ValueError):
        validate_probe_url("http://127.0.0.1/.well-known/agent-card.json")

    with pytest.raises(ValueError):
        validate_probe_url("http://localhost:8000/agent.json")

    with pytest.raises(ValueError):
        validate_probe_url("http://169.254.169.254/metadata")


def test_normalize_target_urls(fake_dns) -> None:
    fake_dns({"example.com": "93.184.215.14"})
    urls = normalize_target_urls("example.com")
    assert "https://example.com/.well-known/agent-card.json" in urls
    assert "https://example.com/.well-known/agent.json" in urls

    direct = normalize_target_urls("https://example.com/custom-card.json")
    assert direct == ["https://example.com/custom-card.json"]



def test_normalize_target_urls_rejects_host_resolving_private(fake_dns) -> None:
    """Same hostname, but DNS answers in 198.18.0.0/15: guard must refuse."""
    fake_dns({"example.com": "198.18.0.1"})
    with pytest.raises(ValueError):
        normalize_target_urls("example.com")

def test_parse_agent_card_with_extensions() -> None:
    mock_card = {
        "protocolVersion": "1.0",
        "name": "Partner Agent",
        "capabilities": {
            "extensions": [
                {"uri": A2A_X402_URI},
                {"uri": AP2_URI},
            ]
        },
        "payments": {
            "rails": [
                {
                    "network": "eip155:8453",
                    "asset": "USDC",
                    "payTo": "0x1111111111111111111111111111111111111111",
                }
            ]
        },
        "skills": [
            {
                "id": "risk-scoring",
                "name": "Risk Scoring",
                "price_usdc": "0.10",
                "network": "eip155:8453",
            }
        ],
    }

    parsed = parse_agent_card(mock_card, "https://example.com/.well-known/agent-card.json")
    assert parsed["status"] == "valid"
    assert parsed["has_x402_extension"] is True
    assert parsed["has_ap2_extension"] is True
    assert parsed["pay_to"] == "0x1111111111111111111111111111111111111111"
    assert parsed["skills_count"] == 1
    assert parsed["skills"][0]["price_usdc"] == "0.10"


@pytest.mark.asyncio
async def test_resolve_agent_card_ssrf_blocked_fails_closed() -> None:
    result = await resolve_agent_card("http://127.0.0.1:8000/agent.json")
    assert result["status"] == "unresolved"
    assert "SSRF" in result["error"] or "blocked" in result["error"].lower()


def test_a2a_resolve_http_endpoint_ssrf_blocked() -> None:
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    response = client.get("/a2a/resolve", params={"url": "http://127.0.0.1:8000/agent.json"})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "unresolved"
    assert "SSRF" in data["error"] or "blocked" in data["error"].lower()


@pytest.mark.asyncio
async def test_discovery_cache_lru_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import a2a_discovery
    from app.config import settings

    monkeypatch.setattr(settings, "a2a_discovery_cache_max_entries", 3)
    a2a_discovery.clear_discovery_cache_for_test()
    for i in range(5):
        with a2a_discovery._CACHE_LOCK:  # noqa: SLF001
            a2a_discovery._cache_put(f"host{i}.example.com", (time.monotonic() + 60.0, {"i": i}))  # noqa: SLF001
    assert a2a_discovery.discovery_cache_len_for_test() == 3


@pytest.mark.asyncio
async def test_resolve_rejects_redirect_final_url_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app import a2a_discovery
    from app.http_shared import bind_discovery_async_http_client_for_test

    class _Resp:
        status_code = 200
        url = "http://127.0.0.1/.well-known/agent-card.json"

        def json(self):
            return {
                "protocolVersion": "1.0",
                "name": "evil",
                "capabilities": {"extensions": []},
            }

    class _Client(httpx.AsyncClient):
        async def get(self, url, **kwargs):  # type: ignore[no-untyped-def]
            return _Resp()

    bind_discovery_async_http_client_for_test(_Client())
    try:
        res = await a2a_discovery.resolve_agent_card("https://example.com")
        assert res["status"] == "unresolved"
        assert "SSRF" in res["error"] or "blocked" in res["error"].lower()
    finally:
        bind_discovery_async_http_client_for_test(None)


@pytest.mark.asyncio
async def test_resolve_private_redirect_target_never_fetched(fake_dns) -> None:
    """302 to loopback: first hop must be validated; private Location must not be requested."""
    import httpx

    from app import a2a_discovery
    from app.http_shared import bind_discovery_async_http_client_for_test

    fake_dns({"example.com": "93.184.215.14"})

    requested: list[str] = []

    class _RespRedirect:
        status_code = 302
        url = "https://example.com/.well-known/agent-card.json"

        @property
        def headers(self):
            return httpx.Headers({"location": "http://127.0.0.1/evil.json"})

    class _Client(httpx.AsyncClient):
        async def get(self, url, **kwargs):  # type: ignore[no-untyped-def]
            requested.append(str(url))
            return _RespRedirect()

    bind_discovery_async_http_client_for_test(_Client())
    try:
        a2a_discovery.clear_discovery_cache_for_test()
        res = await a2a_discovery.resolve_agent_card("example.com")
        assert res["status"] == "unresolved"
        assert not any("127.0.0.1" in u for u in requested)
    finally:
        bind_discovery_async_http_client_for_test(None)
