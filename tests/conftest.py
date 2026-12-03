"""Shared pytest fixtures.

Hermetic by default: a local mock x402 facilitator + CDP discovery server is
started for the whole session and wired in via X402_FACILITATOR_URL /
CDP_DISCOVERY_URL (env vars propagate to stdio subprocess tests; the in-process
`settings` singleton is patched directly). Set X402_LIVE_TESTS=1 to run against
the real x402.org facilitator and Coinbase discovery API instead.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LIVE_TESTS = os.environ.get("X402_LIVE_TESTS") == "1"
os.environ.setdefault("X402_PAY_TO_ADDRESS", "0x0d25A44f74868eCE53B305C97139CF4B62963410")

# Wire-format (camelCase) SupportedResponse the x402 SDK expects from
# GET {facilitator}/supported — mirrors x402.org for Base + Base Sepolia.
_MOCK_SUPPORTED = {
    "kinds": [
        {"x402Version": 2, "scheme": "exact", "network": "eip155:84532"},
        {"x402Version": 2, "scheme": "exact", "network": "eip155:8453"},
        # x402.org also advertises Solana mainnet — the multichain seller
        # tests need it in supported kinds or scheme resolution fails.
        {
            "x402Version": 2,
            "scheme": "exact",
            "network": "solana:EtWTRABZaYq6iMfeYKouRu166VU2xqa1",
        },
    ],
    "extensions": [],
    "signers": {},
}

_MOCK_DISCOVERY = {
    "items": [
        {
            "resource": "https://example-paid-api.test/data",
            "type": "http",
            "x402Version": 2,
            "accepts": [
                {
                    "scheme": "exact",
                    "network": "eip155:84532",
                    "amount": "10000",
                    "asset": "USDC",
                }
            ],
            "metadata": {"description": "Mock paid endpoint for tests"},
        }
    ]
}


class _MockX402Backend(BaseHTTPRequestHandler):
    """Local stand-in for the x402 facilitator and CDP discovery API."""

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        path = self.path.split("?", 1)[0]
        if path == "/facilitator/supported":
            self._send_json(_MOCK_SUPPORTED)
        elif path == "/discovery/resources":
            self._send_json(_MOCK_DISCOVERY)
        else:
            self._send_json({"error": "not found"}, status=404)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session", autouse=True)
def mock_x402_backend():
    """Session-wide mock facilitator/discovery server (unless X402_LIVE_TESTS=1).

    Sets env vars so stdio-subprocess servers pick up the mock, and patches the
    already-instantiated in-process `settings` singleton for direct-call tests.
    """
    if LIVE_TESTS:
        yield None
        return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockX402Backend)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    facilitator_url = f"http://127.0.0.1:{port}/facilitator"
    discovery_url = f"http://127.0.0.1:{port}/discovery/resources"

    old_env = {
        "X402_FACILITATOR_URL": os.environ.get("X402_FACILITATOR_URL"),
        "CDP_DISCOVERY_URL": os.environ.get("CDP_DISCOVERY_URL"),
        "X402_PAY_TO_ADDRESS": os.environ.get("X402_PAY_TO_ADDRESS"),
    }
    os.environ["X402_FACILITATOR_URL"] = facilitator_url
    os.environ["CDP_DISCOVERY_URL"] = discovery_url
    if not os.environ.get("X402_PAY_TO_ADDRESS"):
        os.environ["X402_PAY_TO_ADDRESS"] = "0x0d25A44f74868eCE53B305C97139CF4B62963410"

    from app.config import settings

    old_settings = (
        settings.x402_facilitator_url,
        settings.cdp_discovery_url,
        settings.x402_pay_to_address,
    )
    settings.x402_facilitator_url = facilitator_url
    settings.cdp_discovery_url = discovery_url
    if not settings.x402_pay_to_address:
        settings.x402_pay_to_address = "0x0d25A44f74868eCE53B305C97139CF4B62963410"

    yield {"facilitator_url": facilitator_url, "discovery_url": discovery_url}

    settings.x402_facilitator_url, settings.cdp_discovery_url, settings.x402_pay_to_address = old_settings
    for key, value in old_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    server.shutdown()


class _Handler402(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        self.send_response(402)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def probe_402_url() -> str:
    """Local HTTP server returning 402 — avoids flaky httpbin.org outages."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler402)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}/paid"
    server.shutdown()


@pytest.fixture(autouse=True)
def _clear_challenge_cache():
    """The 402-challenge cache is module-level and would otherwise leak a built
    header (and its stubbed build_seller_requirements output) across tests."""
    from app import challenge_cache

    challenge_cache.clear()
    yield
    challenge_cache.clear()


@pytest.fixture(autouse=True)
def _clear_mn_property_cache():
    """Adapter tests (olas/nevermined) hit live Minneapolis ArcGIS for the
    sample address and would otherwise leak that join into mocked MN tests."""
    from app import mn_compliance

    mn_compliance._cache.clear()
    yield
    mn_compliance._cache.clear()


@pytest.fixture(scope="session", autouse=True)
def isolated_swarm_registry(tmp_path_factory):
    """Point the swarm registry singleton at a tmp products file so tests
    never read or write the operator's real ledger/products.json."""
    from app.swarm.registry import swarm_registry

    old_path = swarm_registry.persist_path
    old_products = dict(swarm_registry._products)
    swarm_registry.persist_path = (
        tmp_path_factory.mktemp("swarm-registry") / "products.json"
    )
    swarm_registry._products.clear()
    swarm_registry._settled_txs.clear()
    yield
    swarm_registry.persist_path = old_path
    swarm_registry._products = old_products


@pytest.fixture(scope="session", autouse=True)
def _no_production_ledger_store():
    """Tests never write to the Redis ledger, even if REDIS_URL is exported.

    A developer shell with the production REDIS_URL used to append fixture rows
    (0xdeadbeef, 0xabc, 0xcatalog0, …) to the live revenue ledger on every run.
    """
    from app import ledger_store as store_module

    old = store_module.ledger_store
    store_module.ledger_store = None
    yield
    store_module.ledger_store = old


# Documentation-range-adjacent public IPv4 (example.com's historical A record).
PUBLIC_TEST_IP = "93.184.215.14"


@pytest.fixture
def fake_dns(monkeypatch):
    """Hermetic DNS for SSRF-guard tests.

    CI runners can resolve public names to private/benchmark ranges (the box
    runner maps example.com -> 198.18.0.1), and offline runners can't resolve
    at all. Call ``fake_dns({"example.com": "93.184.215.14"})`` to pin answers;
    unknown hosts raise ``socket.gaierror`` so nothing leaks to real DNS.
    """
    import socket

    def install(mapping: dict[str, str]) -> None:
        def _getaddrinfo(host, port, *args, **kwargs):
            ip = mapping.get(str(host).lower())
            if ip is None:
                raise socket.gaierror(socket.EAI_NONAME, f"fake_dns: no record for {host!r}")
            family = socket.AF_INET6 if ":" in ip else socket.AF_INET
            return [(family, socket.SOCK_STREAM, 6, "", (ip, port or 0))]

        monkeypatch.setattr(socket, "getaddrinfo", _getaddrinfo)

    return install
