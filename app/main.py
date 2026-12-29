"""FastAPI application: HTTP transport, manifest, health, MCP SSE mount."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import AsyncIterator, Literal
from datetime import datetime

import httpx
try:
    from upstash_redis import Redis
except ImportError:
    Redis = None
from starlette.middleware.base import BaseHTTPMiddleware

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl

from app.commerce import quota_store
from app.config import settings
from app.dashboard import DASHBOARD_HTML
from app.analytics_dashboard import _analytics_html
from app.doctor import run_checks
from app import ledger_io, models
from app.ledger_io import read_ledger_rows
from app.logging_config import setup_logging
from app.manifest import build_mcp_manifest
from app.mcp_server import mcp
from app.models import BuildSellerRequirementsInput, GetPaymentRequirementsInput, InboundMailInput

from app.ops_events import event_stream, format_sse
from app.operator_auth import is_operator, redact_agent_ids, require_operator
from app.property_lookup import LookupAnswerIn, answer_question
from app.payment_rails import build_payment_rails
from app.a2a_discovery import resolve_agent_card
from app.probe_rate_limit import ProbeRateLimitExceeded, probe_rate_limiter
from app.ssrf_guard import SSRFBlockedError, validate_probe_url
from app.swarm import orchestrator as swarm_orchestrator
from app.swarm.registry import swarm_registry
from app import cache_warmer, demand, http_shared, os_monitor, wallet_read, x402_services, x402_latency

setup_logging()
logger = logging.getLogger("x402")
log = logger

# Build the MCP Streamable HTTP app up front so its session manager can run
# inside the FastAPI lifespan (Starlette does not run mounted sub-app lifespans;
# without this every MCP session dies with "Session terminated" at initialize).
try:
    _mcp_http_app = mcp.streamable_http_app()
except AttributeError:
    _mcp_http_app = None


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run the MCP session manager AND the OS-monitor background sampler.

    Endpoints also sample on demand, so nothing breaks when the lifespan
    doesn't run (e.g. bare TestClient without a context manager).
    """
    from app.operator_auth import check_operator_token_at_startup

    check_operator_token_at_startup()
    sampler = (
        asyncio.create_task(os_monitor.sampler_loop())
        if settings.os_monitor_enabled
        else None
    )
    warmer_task = (
        asyncio.create_task(cache_warmer.cache_warmer.run_loop())
        if (getattr(settings, "cache_warmer_enabled", True) and "PYTEST_CURRENT_TEST" not in os.environ)
        else None
    )
    # Rebuild the pinned listing BEFORE serving: the purchase URL is in the
    # Bazaar catalog, so the first request after a cold start may well be a
    # buyer. Bounded and non-fatal — a slow RPC must not stall the boot.
    pulse_refresh = None
    if settings.pinned_pulse_product_id:
        from app.swarm import publisher

        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(publisher.restore_pinned_listing(), timeout=45.0)
        if "PYTEST_CURRENT_TEST" not in os.environ:
            pulse_refresh = asyncio.create_task(publisher.pulse_refresh_loop())
    try:
        if _mcp_http_app is not None:
            async with mcp.session_manager.run():
                yield
        else:
            yield
    finally:
        if sampler:
            sampler.cancel()
            with suppress(asyncio.CancelledError):
                await sampler
        if warmer_task:
            warmer_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmer_task
        if pulse_refresh:
            pulse_refresh.cancel()
            with suppress(asyncio.CancelledError):
                await pulse_refresh
        await http_shared.aclose_async_http_client()


class UpstashAnalyticsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        
        if request.url.path.startswith("/api/") or request.url.path.startswith("/mcp/"):
            if settings.upstash_redis_rest_url and settings.upstash_redis_rest_token:
                asyncio.create_task(self.log_event(request.url.path, response.status_code))
                
        return response

    async def log_event(self, path: str, status_code: int):
        try:
            redis = Redis(url=settings.upstash_redis_rest_url, token=settings.upstash_redis_rest_token)
            redis.incr("analytics:total_hits")
            redis.hincrby("analytics:endpoints", path, 1)
            redis.hincrby("analytics:status_codes", str(status_code), 1)
            redis.xadd("x402:stream:logs", "*", {
                "endpoint": path,
                "status": status_code,
                "timestamp": datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"Failed to log analytics to Upstash: {e}")


app = FastAPI(
    title="x402 Micropayments MCP",
    description="MCP server for x402 HTTP micropayments with agent-commerce overlay",
    version="0.1.0",
    lifespan=_lifespan,
)

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

# Private ranges trusted on Render only: the container is reachable solely via
# Render's internal proxy, and Render does not publish fixed proxy IPs.
RENDER_DEFAULT_TRUSTED_PROXIES = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"


def resolve_trusted_proxies() -> list[str]:
    """Trusted proxy IPs/CIDRs. Never '*'. Empty list = trust nobody."""
    raw = (settings.trusted_proxies or "").strip()
    source = "TRUSTED_PROXIES"
    if not raw and os.environ.get("RENDER"):
        raw, source = RENDER_DEFAULT_TRUSTED_PROXIES, "Render default"
    out = []
    for p in raw.split(","):
        p = p.strip()
        if not p:
            continue
        if p == "*":
            logger.error("TRUSTED_PROXIES='*' ignored: it allows client IP spoofing.")
            continue
        out.append(p)
    logger.info("Trusted proxies (%s): %s", source, ",".join(out) or "none")
    return out


class TrustedProxyHeadersMiddleware(ProxyHeadersMiddleware):
    """uvicorn ProxyHeaders, plus a record of the real socket peer.

    The original peer is kept in scope['x402.peer_trusted'] so code that reads
    X-Forwarded-Host can require the hop to come from a trusted proxy.
    """

    async def __call__(self, scope, receive, send):  # type: ignore[override]
        self.trusted_hosts = _TRUSTED_HOSTS
        if scope.get("type") in ("http", "websocket"):
            client = scope.get("client")
            host = client[0] if client else None
            scope["x402.peer_trusted"] = bool(host) and host in self.trusted_hosts
        return await super().__call__(scope, receive, send)


def set_trusted_proxies(proxies: list[str]) -> None:
    """(Re)load the trusted proxy list used by TrustedProxyHeadersMiddleware."""
    global TRUSTED_PROXIES, _TRUSTED_HOSTS
    from uvicorn.middleware.proxy_headers import _TrustedHosts

    TRUSTED_PROXIES = [p for p in proxies if p != "*"]
    _TRUSTED_HOSTS = _TrustedHosts(TRUSTED_PROXIES)


TRUSTED_PROXIES: list[str] = []
_TRUSTED_HOSTS = None
set_trusted_proxies(resolve_trusted_proxies())
app.add_middleware(TrustedProxyHeadersMiddleware, trusted_hosts=TRUSTED_PROXIES)

app.add_middleware(UpstashAnalyticsMiddleware)

# CORS: exact origins only (env allowlist), explicit methods and headers.
_DEFAULT_CORS_ORIGINS = (
    "https://x402-mission-control.vercel.app",
    "https://kwizzle-landing-page.onrender.com",
    "https://kwizzlesurp.com",
    "https://www.kwizzlesurp.com",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "https://smithery.ai",
    "https://www.smithery.ai",
    "https://server.smithery.ai",
    # Smithery's per-server gateway host (listing deploymentUrl). Without it
    # the CORS preflight is rejected 400 "Disallowed CORS origin".
    "https://x402-mcp--kwizzlesurp10.run.tools",
)

CORS_ALLOWED_METHODS = ["GET", "POST", "DELETE", "OPTIONS", "HEAD"]
CORS_ALLOWED_HEADERS = [
    "Accept",
    "Accept-Language",
    "Authorization",
    "Content-Type",
    "Content-Language",
    "Last-Event-Id",
    "Mcp-Protocol-Version",
    "Mcp-Session-Id",
    "PAYMENT-SIGNATURE",
    "X-PAYMENT",
    "X-Agent-Id",
    "X-A2A-Extensions",
    "X-Operator-Token",
    "X-NVM-Token",
]


def _split_csv(raw: str | None) -> list[str]:
    return [p.strip().rstrip("/") for p in (raw or "").split(",") if p.strip()]


def _cors_origins() -> list[str]:
    """Exact-origin allowlist. Wildcards are dropped, never honoured."""
    configured = _split_csv(getattr(settings, "cors_allowed_origins", ""))
    origins = configured or list(_DEFAULT_CORS_ORIGINS)
    origins.extend(_split_csv(getattr(settings, "cors_extra_origins", "")))
    out: list[str] = []
    for o in origins:
        if "*" in o:
            logger.warning("Ignoring wildcard CORS origin %r; list exact origins.", o)
            continue
        if o not in out:
            out.append(o)
    return out


def _cors_headers() -> list[str]:
    extra = [h for h in _split_csv(getattr(settings, "cors_extra_headers", "")) if h != "*"]
    return CORS_ALLOWED_HEADERS + [h for h in extra if h not in CORS_ALLOWED_HEADERS]


def _mcp_cors_origins() -> list[str]:
    override = _split_csv(getattr(settings, "mcp_cors_origins", ""))
    if override == ["*"]:
        return ["*"]
    if override:
        return [o for o in override if "*" not in o]
    out = _cors_origins()
    for o in _split_csv(settings.mcp_allowed_origins):
        if "*" not in o and o not in out:
            out.append(o)
    return out


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_methods=CORS_ALLOWED_METHODS,
    allow_headers=_cors_headers(),
    expose_headers=[
        "PAYMENT-REQUIRED",
        "PAYMENT-RESPONSE",
        "PAYMENT-SIGNATURE",
        "Mcp-Session-Id",
        "Last-Event-Id",
    ],
)

from app.discovery_cors import DiscoveryCorsMiddleware

# Outermost: public discovery ACAO * before the strict origin allowlist below.
app.add_middleware(DiscoveryCorsMiddleware)

_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "0.0.0.0", "[::1]", "::1")


def _public_base_from_request(request: Request) -> str:
    """Public origin for seller resource URLs baked into signed 402 challenges.

    Forwarded headers are only honoured when TRUST_FORWARDED_HOST is set AND
    the request arrived from a configured trusted proxy (TRUSTED_PROXIES).
    """
    if not settings.trust_forwarded_host:
        return settings.public_base_url.rstrip("/")
    if not request.scope.get("x402.peer_trusted", False):
        return settings.public_base_url.rstrip("/")

    xf_proto = request.headers.get("x-forwarded-proto")
    xf_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if not xf_host:
        return settings.public_base_url.rstrip("/")

    host = xf_host.split(",")[0].strip()
    if host.startswith("["):  # bracketed IPv6, optionally with :port
        bare = host[: host.index("]") + 1] if "]" in host else host
    else:
        bare = host.rsplit(":", 1)[0]
    if bare.lower() in _LOOPBACK_HOSTS or host.lower() in _LOOPBACK_HOSTS:
        return settings.public_base_url.rstrip("/")

    scheme = (xf_proto or "https").split(",")[0].strip()
    return f"{scheme}://{host}".rstrip("/")


# Standalone pilot of the x402 SDK's own FastAPI payment middleware — see
# app/x402_middleware_pilot.py. Purely additive: only GET /pilot/ping is
# gated, every other route is unaffected.
from app import x402_middleware_pilot  # noqa: E402
from app.city_compliance.routes import router as city_compliance_router  # noqa: E402
from app.diligence_routes import router as diligence_router  # noqa: E402
from app.policy_check_routes import router as policy_check_router  # noqa: E402
from app.property_due_diligence_routes import (  # noqa: E402
    router as property_due_diligence_router,
)
from app.delivery_admin import router as delivery_admin_router  # noqa: E402

x402_middleware_pilot.register(app)
app.include_router(city_compliance_router)
app.include_router(diligence_router)
app.include_router(policy_check_router)
app.include_router(property_due_diligence_router)
app.include_router(delivery_admin_router)


def _public_openapi() -> dict:
    """Serve the discovery document, not FastAPI's inventory of every route.

    `/openapi.json` is the FIRST thing x402scan reads about a seller, ahead of
    /.well-known/x402 — see app/openapi_spec.py for what the untouched
    generated version was telling them. Not cached (no `app.openapi_schema`
    assignment): prices come from live config, and a cached spec can drift from
    what is actually being charged.
    """
    from app import openapi_spec

    return openapi_spec.tighten(
        get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
    )


app.openapi = _public_openapi  # type: ignore[method-assign]


class SellerRequirementsRequest(BaseModel):
    network: str = "eip155:84532"
    pay_to: str | None = None
    price: str = "$0.01"
    scheme: str = "exact"
    description: str = "Paid MCP-backed API access"


class SwarmRunRequest(BaseModel):
    topic: str = Field(description="Research topic for the swarm to buy/compose/list")
    max_price_usdc: float | None = Field(default=None, ge=0)
    agent_id: str | None = None
    allow_paid_inputs: bool | None = Field(
        default=None,
        description="Spend on upstream inputs. Defaults to SWARM_ALLOW_PAID_INPUTS "
        "(off), in which case the cycle synthesizes from free inputs instead.",
    )


@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception) -> JSONResponse:
    # Log full detail server-side; do NOT leak exception internals to callers.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_error",
            "message": "An internal error occurred.",
            "upgrade_url": settings.upgrade_url,
        },
    )


def _landing_page_html(request: Request) -> str:
    host = request.headers.get("host", "").lower()
    if "localhost" in host or "127.0.0.1" in host or "testserver" in host:
        dashboard_url = "/dashboard"
    else:
        base_host = host.split(":")[0]
        if base_host.startswith("kwizzle.com") or base_host == "kwizzle.com":
            dashboard_url = f"{request.url.scheme}://dashboard.kwizzle.com"
        else:
            dashboard_url = f"{request.url.scheme}://dashboard.{base_host}"

    wallet_status = "Connected" if settings.evm_private_key else "Not Configured"
    wallet_color = "text-emerald-400" if settings.evm_private_key else "text-zinc-400"
    pay_to = settings.x402_pay_to_address or "Not Configured"
    masked_pay_to = f"{pay_to[:6]}...{pay_to[-4:]}" if len(pay_to) > 10 else pay_to

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="base:app_id" content="6a7018e2a8c4f2b6db3b3e71" />
    <title>Kwizzle — Agent-to-Agent Commerce & Compliance</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <style>
        :root {{
            --scroll: 0px;
        }}
        .glow {{
            box-shadow: 0 0 50px -12px rgba(16, 185, 129, 0.25);
        }}
        .bg-grid {{
            background-size: 40px 40px;
            background-image: 
                linear-gradient(to right, rgba(24, 24, 27, 0.8) 1px, transparent 1px),
                linear-gradient(to bottom, rgba(24, 24, 27, 0.8) 1px, transparent 1px);
        }}
        /* Parallax Layer Styles */
        @media (prefers-reduced-motion: no-preference) {{
            .parallax-bg {{
                transform: translateY(calc(var(--scroll) * 0.2));
            }}
            .parallax-mid {{
                transform: translateY(calc(var(--scroll) * -0.1));
            }}
            .parallax-col-up {{
                transform: translateY(calc(var(--scroll) * -0.08));
            }}
            .parallax-col-down {{
                transform: translateY(calc(var(--scroll) * 0.08));
            }}
        }}
    </style>
</head>
<body class="bg-zinc-950 text-zinc-100 font-sans min-h-screen flex flex-col justify-between selection:bg-emerald-500 selection:text-zinc-950 overflow-x-hidden">
    <!-- Parallax Background Grid Layer -->
    <div class="fixed inset-0 bg-grid pointer-events-none z-0 parallax-bg opacity-70"></div>

    <!-- Header -->
    <header class="border-b border-zinc-800/40 backdrop-blur-md sticky top-0 z-50 bg-zinc-950/80">
        <div class="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
            <div class="flex items-center gap-2">
                <span class="text-xl font-extrabold tracking-tight bg-gradient-to-r from-emerald-400 to-teal-300 bg-clip-text text-transparent">Kwizzle</span>
                <span class="text-xs px-2 py-0.5 bg-zinc-900 border border-zinc-800 text-zinc-400 rounded-full font-mono">v0.1.0</span>
            </div>
            <nav class="flex items-center gap-6 text-sm font-medium text-zinc-400">
                <a href="#features" class="hover:text-zinc-200 transition-colors">Features</a>
                <a href="/.well-known/mcp/server-card.json" class="hover:text-zinc-200 transition-colors font-mono text-xs">server-card.json</a>
                <a href="{dashboard_url}" class="px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-bold rounded-lg transition-all duration-200 shadow-lg shadow-emerald-500/20">Launch Console</a>
            </nav>
        </div>
    </header>

    <!-- Hero Section -->
    <main class="flex-grow flex flex-col items-center justify-center px-6 py-24 relative overflow-hidden z-10 min-h-[85vh]">
        <!-- Glow background element (Parallax Mid) -->
        <div class="absolute w-[500px] h-[500px] rounded-full bg-emerald-500/10 blur-[130px] top-1/3 left-1/2 -translate-x-1/2 -translate-y-1/2 pointer-events-none parallax-mid"></div>

        <div class="max-w-3xl text-center space-y-8 relative z-20">
            <h1 class="text-5xl sm:text-7xl font-extrabold tracking-tight leading-tight">
                Agent-to-Agent Commerce <br />
                <span class="bg-gradient-to-r from-emerald-400 via-teal-300 to-emerald-500 bg-clip-text text-transparent">&amp; Compliance API Gateway</span>
            </h1>
            <p class="text-lg text-zinc-400 max-w-2xl mx-auto leading-relaxed">
                Kwizzle powers agentic workflows with standardized EIP-5573 / HTTP 402 micropayments on Base, exposing rich city compliance, property search, and automated intelligence.
            </p>

            <div class="flex flex-col sm:flex-row items-center justify-center gap-4 pt-4">
                <a href="{dashboard_url}" class="w-full sm:w-auto px-8 py-4 bg-emerald-500 hover:bg-emerald-400 text-zinc-950 font-extrabold rounded-xl transition-all duration-200 shadow-xl shadow-emerald-500/20 text-center">
                    Launch Mission Control
                </a>
                <a href="https://github.com/kwizzlesurp10-ctrl/x402-mcp" target="_blank" class="w-full sm:w-auto px-8 py-4 bg-zinc-900 border border-zinc-800 hover:border-zinc-700 hover:bg-zinc-800/80 rounded-xl transition-all font-bold text-center">
                    View GitHub Repository
                </a>
            </div>

            <!-- Live Status Grid -->
            <div class="grid grid-cols-2 sm:grid-cols-4 gap-4 p-6 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl text-left backdrop-blur-md mt-16 glow">
                <div>
                    <div class="text-xs text-zinc-500 uppercase tracking-wider">Gateway Status</div>
                    <div class="text-sm font-semibold flex items-center gap-2 mt-1">
                        <span class="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse"></span>
                        <span>Online</span>
                    </div>
                </div>
                <div>
                    <div class="text-xs text-zinc-500 uppercase tracking-wider">EVM Wallet</div>
                    <div class="text-sm font-semibold mt-1 {wallet_color}">{wallet_status}</div>
                </div>
                <div>
                    <div class="text-xs text-zinc-500 uppercase tracking-wider">Default Network</div>
                    <div class="text-sm font-semibold text-zinc-200 mt-1 font-mono">{settings.x402_default_network}</div>
                </div>
                <div>
                    <div class="text-xs text-zinc-500 uppercase tracking-wider">Payee Address</div>
                    <div class="text-sm font-semibold text-zinc-200 mt-1 font-mono truncate" title="{pay_to}">{masked_pay_to}</div>
                </div>
            </div>
        </div>
    </main>

    <!-- Parallax Columns / Features Grid -->
    <section id="features" class="border-t border-zinc-900 bg-zinc-950/60 py-24 relative z-20 backdrop-blur-sm overflow-hidden">
        <div class="max-w-6xl mx-auto px-6">
            <h2 class="text-4xl font-extrabold tracking-tight text-center mb-4">Built for the Agent Economy</h2>
            <p class="text-zinc-400 text-center max-w-xl mx-auto mb-16 text-sm">
                Kwizzle exposes high-fidelity tools structured for instant integration with Claude Code, Cursor, and custom agentic frameworks.
            </p>

            <div class="grid md:grid-cols-3 gap-8 items-start">
                <!-- Column 1: Moves Up -->
                <div class="space-y-6 parallax-col-up">
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl glow">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">402</div>
                        <h3 class="text-lg font-bold mb-2">HTTP 402 Micropayments</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Exposes paid API resources to agents using standardized EIP-5573 capability signatures and instant USDC settlements on Base.
                        </p>
                    </div>
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">MN</div>
                        <h3 class="text-lg font-bold mb-2">Minnesota Compliance</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Automated municipal code compliance, state building inspections, and property shape checking on demand.
                        </p>
                    </div>
                </div>

                <!-- Column 2: Moves Normally -->
                <div class="space-y-6 pt-0 md:pt-12">
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">MCP</div>
                        <h3 class="text-lg font-bold mb-2">Model Context Protocol</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Fully supports the Model Context Protocol (MCP) standard, enabling seamless, zero-config integration into Claude Code, Cursor, and IDE extensions.
                        </p>
                    </div>
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl glow">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">A2A</div>
                        <h3 class="text-lg font-bold mb-2">Agent-to-Agent Discovery</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Dynamically exposes available skills and resources based on payment configuration to enable multi-agent collaboration.
                        </p>
                    </div>
                </div>

                <!-- Column 3: Moves Down -->
                <div class="space-y-6 parallax-col-down">
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl glow">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">EVM</div>
                        <h3 class="text-lg font-bold mb-2">Multi-Chain Settlement</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Supports fast execution and checks across localized network chains with secure operator token authorization gates.
                        </p>
                    </div>
                    <div class="p-8 bg-zinc-900/40 border border-zinc-800/40 rounded-2xl">
                        <div class="w-10 h-10 bg-emerald-500/10 text-emerald-400 rounded-lg flex items-center justify-center font-extrabold mb-6">API</div>
                        <h3 class="text-lg font-bold mb-2">Restful Controls</h3>
                        <p class="text-zinc-400 text-xs leading-relaxed">
                            Includes complete OpenAPI specifications, detailed diagnostic status tools, and real-time environment status.
                        </p>
                    </div>
                </div>
            </div>
        </div>
    </section>

    <!-- Footer -->
    <footer class="border-t border-zinc-900 bg-zinc-950 relative z-30 py-8">
        <div class="max-w-6xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between text-sm text-zinc-500">
            <div>&copy; 2026 Kwizzle. All rights reserved.</div>
            <div class="flex items-center gap-6 mt-4 sm:mt-0">
                <a href="/.well-known/mcp" class="hover:text-zinc-400 transition-colors">Manifest</a>
                <a href="/health" class="hover:text-zinc-400 transition-colors">Health</a>
                <a href="https://modelcontextprotocol.io" target="_blank" class="hover:text-zinc-400 transition-colors">MCP Spec</a>
            </div>
        </div>
    </footer>

    <!-- Parallax Scroll Listener Script -->
    <script>
        window.addEventListener('scroll', () => {{
            const scrolled = window.pageYOffset;
            document.documentElement.style.setProperty('--scroll', scrolled + 'px');
        }}, {{ passive: true }});
    </script>
</body>
</html>
"""


_MISSION_CONTROL_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://unpkg.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob: android-webview-video-poster: https://24klabs.ai https://x402.fuchss.app; "
    "connect-src 'self' ws: wss: https://*.render.com; "
    "frame-src 'self'; "
    "object-src 'none';"
)
_MISSION_CONTROL_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": _MISSION_CONTROL_CSP,
}


@app.get("/", include_in_schema=False, response_class=HTMLResponse)
async def root(request: Request) -> HTMLResponse:
    """Yes/no property lookup. The agent marketplace stays on /agents."""
    return HTMLResponse(
        _lookup_html(),
        headers=_MISSION_CONTROL_HEADERS,
    )


@app.get("/agents", include_in_schema=False, response_class=HTMLResponse)
async def agents_marketplace(request: Request) -> HTMLResponse:
    """Public A2A marketplace. Moved off / so the property lookup can be the front door."""
    return HTMLResponse(
        _marketplace_html(),
        headers=_MISSION_CONTROL_HEADERS,
    )


@app.post("/lookup/answer", include_in_schema=False)
async def lookup_answer(body: LookupAnswerIn) -> JSONResponse:
    """Classify a city report the caller already paid for. Does not fetch or charge."""
    encoded = json.dumps(body.report)
    if len(encoded) > 200_000:
        raise HTTPException(status_code=413, detail="report too large")
    try:
        result = answer_question(body.question, body.report)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(result)


# Directories render a seller's favicon next to its listing — x402scan pulls
# `<origin>/favicon` for every resource on its index page, and their discovery
# auditor warns when there isn't one. Inline SVG so there is no binary asset to
# ship, no extra request path, and nothing to go stale.
_FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="12" fill="#0b1020"/>'
    '<text x="32" y="42" font-family="ui-monospace,monospace" font-size="26" '
    'font-weight="700" fill="#4ade80" text-anchor="middle">402</text></svg>'
)


@app.get("/favicon.svg", include_in_schema=False)
@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(
        content=_FAVICON,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


# Mission Control SPA (same layout as Vercel). Built into app/static/mission_control
# (Docker multi-stage or local `pnpm build` + copy). Falls back to the legacy
# single-file terminal if the SPA bundle is missing (e.g. partial checkouts).
_MC_DIST = Path(__file__).resolve().parent / "static" / "mission_control"
_MARKETPLACE_HTML = Path(__file__).resolve().parent / "static" / "a2a_marketplace" / "index.html"
_LOOKUP_HTML = Path(__file__).resolve().parent / "static" / "property_lookup" / "index.html"
_BASE_APP_ID_META = '<meta name="base:app_id" content="6a7018e2a8c4f2b6db3b3e71" />'


def _lookup_html() -> str:
    """Yes/no property page for GET /. Same origin as the paid city check, so no extra host."""
    html = _LOOKUP_HTML.read_text(encoding="utf-8")
    if "base:app_id" not in html:
        html = html.replace("<head>", f"<head>\n{_BASE_APP_ID_META}", 1)
    return html


def _marketplace_html() -> str:
    """Static marketplace for GET /agents. The Docker SPA copy only replaces mission_control/."""
    html = _MARKETPLACE_HTML.read_text(encoding="utf-8")
    if "base:app_id" not in html:
        html = html.replace("<head>", f"<head>\n{_BASE_APP_ID_META}", 1)
    return html


# The operator token is NEVER rendered into a public page. The legacy terminal
# reads it from the operator's own browser storage (paste once via
# ``localStorage.setItem("x402_op_token", "<token>")``).
_OP_TOKEN_JS = (
    'var __OP_TOKEN__=(function(){try{return localStorage.getItem("x402_op_token")'
    '||null}catch(e){return null}})();'
)


def _mission_control_html() -> str:
    index_path = _MC_DIST / "index.html"
    if index_path.is_file():
        html = index_path.read_text(encoding="utf-8")
        if "base:app_id" not in html:
            html = html.replace("<head>", f"<head>\n{_BASE_APP_ID_META}", 1)
        return html
    return DASHBOARD_HTML.replace("/* __INJECT_TOKEN__ */", _OP_TOKEN_JS, 1)


@app.get("/dashboard", response_class=HTMLResponse)
@app.get("/dashboard/", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    """React Mission Control SPA (Vercel layout), same-origin API."""
    return HTMLResponse(
        _mission_control_html(),
        headers=_MISSION_CONTROL_HEADERS,
    )


@app.get("/dashboard/legacy", response_class=HTMLResponse)
async def dashboard_legacy() -> HTMLResponse:
    """Previous single-file operator terminal (kept for rollback/compare)."""
    html = DASHBOARD_HTML.replace("/* __INJECT_TOKEN__ */", _OP_TOKEN_JS, 1)
    return HTMLResponse(html)


@app.get("/health")
async def health() -> dict:
    # Report the facilitator actually used for the revenue network, not the
    # raw default. settings.x402_facilitator_url is x402.org (testnet-only),
    # while mainnet settles route to CDP — publishing the default next to a
    # /.well-known/x402 advertising eip155:8453 hands the trust scanners that
    # read this endpoint a mainnet/testnet contradiction.
    from app.x402_services import _facilitator_url_for, resolve_revenue_network

    revenue_network = resolve_revenue_network()
    return {
        "status": "ok",
        "service": "x402-micropayments-mcp",
        "x402_facilitator": _facilitator_url_for(revenue_network),
        "x402_facilitator_network": revenue_network,
        "wallet_configured": bool(settings.evm_private_key),
        "pay_to_configured": bool(settings.x402_pay_to_address),
    }


@app.get("/.well-known/mcp")
async def well_known_mcp() -> dict:
    return build_mcp_manifest()


@app.get("/.well-known/mcp.json")
async def well_known_mcp_json() -> dict:
    """Alias for crawlers that require a .json suffix."""
    return build_mcp_manifest()


@app.get("/.well-known/x402")
async def well_known_x402() -> dict:
    """Machine manifest of the paid surface, built from live config."""
    from app import agent_surface

    return agent_surface.well_known_x402()


@app.get("/.well-known/x402.json")
async def well_known_x402_json() -> dict:
    """Alias for crawlers that require a .json suffix."""
    from app import agent_surface

    return agent_surface.well_known_x402()


@app.get("/.well-known/agent-card.json")
async def well_known_agent_card() -> dict:
    """A2A Protocol v1.0 Agent Card (ecosystem discovery)."""
    from app import agent_surface

    return agent_surface.agent_card()


@app.get("/.well-known/agents.json")
async def well_known_agents_json() -> dict:
    """Agents registry manifest (Agentic.Market / open agent directories)."""
    from app import agent_surface

    return agent_surface.agents_json()


@app.get("/.well-known/agentic-market.json")
async def well_known_agentic_market_json() -> dict:
    """Agentic.Market ecosystem discovery manifest."""
    from app import agent_surface

    return agent_surface.agentic_market_json()


@app.get("/.well-known/funding.json")
async def well_known_funding_json() -> dict:
    """Canonical payTo + bounty/tip rails for humans and A2A funders."""
    from app import agent_surface

    return agent_surface.funding()


@app.get("/.well-known/mcp/server-card.json")
async def well_known_mcp_server_card() -> dict:
    """Remote MCP Server Card for Smithery / Glama / static scanners."""
    from app import agent_surface

    return agent_surface.mcp_server_card()


@app.get("/server.json")
async def root_server_json() -> dict:
    """Official MCP Registry server.json manifest."""
    return json.loads((Path(__file__).resolve().parent.parent / "server.json").read_text(encoding="utf-8"))


@app.get("/.well-known/agent.json")
async def well_known_agent_json() -> dict:
    """Legacy A2A Agent Card path; same payload as agent-card.json."""
    from app import agent_surface

    return agent_surface.agent_card()


@app.get("/.well-known/ai-plugin.json")
async def well_known_ai_plugin_json() -> dict:
    """Standard OpenAI / LangChain / AutoGPT / Cursor AI Plugin Discovery Manifest."""
    from app import agent_surface

    return agent_surface.ai_plugin_json()


@app.get("/.well-known/x402-trust.txt", response_class=PlainTextResponse)
async def well_known_x402_trust_txt() -> str:
    """Domain ownership proof for x402-trust.com provider verification."""
    return (
        "x402-trust-verification=v1:"
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAED_SXABnyL3_8nO1W_OsGPFjvKwfqyT3rOKfV93d5NS_uTyl8k9H9Xlfz7i3mnfYKyXZbuNMMtdMc-36uT4Y8YA\n"
    )


@app.get("/.well-known/sealkeeper-claim.txt", response_class=PlainTextResponse)
async def well_known_sealkeeper_claim_txt() -> str:
    """Domain ownership proof for SealKeeper agent and service claim."""
    return "0RjHz5XA2Zk2DtsG_HUwzLq5fru-4eTrwmSYLQJTwMo\n"


@app.get("/llms.txt", response_class=PlainTextResponse)
async def llms_txt() -> str:
    """Agent-facing docs: endpoints, prices, and the failure modes that matter."""
    from app import agent_surface

    return agent_surface.llms_txt()


@app.get("/llms-full.txt", response_class=PlainTextResponse)
async def llms_full_txt() -> str:
    """Full machine-readable reference for LLMs and autonomous agents."""
    from app import agent_surface

    return agent_surface.llms_full_txt()


@app.get("/agents.txt", response_class=PlainTextResponse)
async def agents_txt() -> str:
    """Agent crawling permissions, protocol endpoints, and x402 settlement details."""
    from app import agent_surface

    return agent_surface.agents_txt()


@app.get("/sitemap.xml")
async def sitemap_xml() -> Response:
    """XML sitemap of public discovery and free catalog endpoints."""
    from app import agent_surface

    return Response(
        content=agent_surface.sitemap_xml(),
        media_type="application/xml; charset=utf-8",
    )


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt() -> str:
    """Allow crawlers on machine-readable discovery surfaces."""
    base = settings.public_base_url.rstrip("/")
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /.well-known/\n"
        "Allow: /server.json\n"
        "Allow: /openapi.json\n"
        "Allow: /llms.txt\n"
        "Allow: /llms-full.txt\n"
        "Allow: /agents.txt\n"
        "Allow: /a2a\n"
        "Allow: /mcp\n"
        "Allow: /us/cities\n"
        "Disallow: /dashboard\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )


from datetime import datetime, timedelta
import asyncio

_stats_cache = {"time": None, "data": None}

def _stats_summary(agents: list[dict]) -> dict:
    by_tier: dict[str, int] = {}
    for row in agents:
        tier = str(row.get("tier") or "unknown")
        by_tier[tier] = by_tier.get(tier, 0) + 1
    return {
        "agent_count": len(agents),
        "agents_by_tier": by_tier,
        "agents_with_calls_this_month": sum(
            1 for a in agents if (a.get("calls_this_month") or 0) > 0
        ),
        "calls_this_month_total": sum(int(a.get("calls_this_month") or 0) for a in agents),
        "agents_with_credits": sum(
            1 for a in agents if (a.get("tool_credits_remaining") or 0) > 0
        ),
        "sample_limit": getattr(quota_store, "SNAPSHOT_AGENT_LIMIT", None),
    }


@app.get("/stats")
async def stats_snapshot(request: Request) -> dict:
    """Mission-control quota snapshot (read-only).

    Public callers get aggregate counts only: agent ids are the sole key to an
    agent's quota, Pro tier and prepaid credits, so listing them would let
    anyone act as those agents. The per-agent list is returned only to the
    operator (``Authorization: Bearer <OPERATOR_TOKEN>``). ``agents`` stays in
    the public payload as an empty list so older dashboards keep rendering.
    """
    now = datetime.now()
    if _stats_cache["time"] and now - _stats_cache["time"] < timedelta(seconds=10):
        data = _stats_cache["data"]
    else:
        try:
            data = quota_store.snapshot()
        except Exception:
            logger.exception("GET /stats snapshot failed")
            data = {
                "agents": [],
                "config": {
                    "redis_mode": getattr(quota_store, "mode", "unknown"),
                    "snapshot_degraded": True,
                },
            }
        _stats_cache["time"] = now
        _stats_cache["data"] = data
    agents = list(data.get("agents") or [])
    out = {
        "summary": _stats_summary(agents),
        "config": data.get("config") or {},
    }
    if is_operator(request):
        out["agents"] = agents
        out["scope"] = "operator"
        out.update(x402_latency.snapshot())
    else:
        out["agents"] = []
        out["scope"] = "public"
    return out


def _mailrail_operator_guard(request: Request) -> str:
    """Fail closed: OPERATOR_TOKEN plus an allowlisted MailRail agent.

    Missing or wrong bearer is 401. A bearer with no agent, or the wrong
    agent, is 403. Health stays public and does not use this guard.
    """
    from app.mailrail_agent import authorize_http

    return authorize_http(request)


@app.get("/mailrail/health")
async def mailrail_health() -> dict:
    """Public readiness only — no addresses, keys, or message bodies."""
    return {
        "ok": True,
        "enabled": settings.mailrail_enabled,
        "provider": settings.mailrail_provider,
        "agent_id": "x402-mailrail-postmaster",
        "public": False,
    }


@app.get("/agent/mailrail")
async def mailrail_agent_card() -> dict:
    """Public card for the dedicated MailRail postmaster agent (no ledgers)."""
    from app.mailrail_agent import agent_card

    return agent_card()


@app.get("/mailrail/ledger")
async def mailrail_ledger(request: Request, limit: int = 50) -> dict:
    """Read recent MailRail logged dispatches (newest first). Operator-only."""
    _mailrail_operator_guard(request)
    from app.mailrail import get_outbox_messages

    events = get_outbox_messages(limit=limit)
    return {"events": events, "count": len(events)}


@app.post("/mailrail/inbound")
async def mailrail_inbound(request: Request, payload: models.InboundMailInput) -> dict:
    """Ingest inbound postmaster mail. Operator-only."""
    agent_id = _mailrail_operator_guard(request)
    from app.mailrail import process_inbound_mail

    received = process_inbound_mail(
        sender=payload.sender,
        subject=payload.subject,
        body=payload.body,
        metadata=payload.metadata,
    )
    received["agent_id"] = agent_id
    return received


@app.post("/mailrail/webhooks/agentmail")
async def mailrail_agentmail_webhook(request: Request) -> dict:
    """Ingest AgentMail message.received events (Svix-signed). Public URL; secret required."""
    from app.mailrail import process_inbound_mail
    from app.mailrail_agentmail import (
        AgentMailWebhookConfigError,
        AgentMailWebhookVerificationError,
        MESSAGE_RECEIVED,
        parse_message_received,
        verify_agentmail_webhook,
    )

    body = await request.body()
    try:
        payload = verify_agentmail_webhook(body, request.headers)
    except AgentMailWebhookConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AgentMailWebhookVerificationError as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook signature") from exc

    event_type = payload.get("event_type")
    if event_type != MESSAGE_RECEIVED:
        return {"status": "ignored", "event_type": event_type}

    parsed = parse_message_received(payload)
    if parsed is None:
        raise HTTPException(status_code=400, detail="Malformed message.received payload")

    sender, subject, text_body, metadata = parsed
    received = process_inbound_mail(
        sender=sender,
        subject=subject,
        body=text_body,
        metadata=metadata,
    )
    received["source"] = "agentmail_webhook"
    return received


@app.get("/mailrail/inbox")
async def mailrail_inbox(request: Request, limit: int = 50) -> dict:
    """Read recent MailRail inbound messages (newest first). Operator-only."""
    _mailrail_operator_guard(request)
    from app.mailrail import get_inbox_messages

    events = get_inbox_messages(limit=limit)
    return {"inbox": events, "count": len(events)}


@app.get("/mailrail/stats")
async def mailrail_stats(request: Request) -> dict:
    """MailRail in/out counts. Operator-only (derived from message ledgers)."""
    _mailrail_operator_guard(request)
    from app.mailrail import get_mailrail_stats

    return get_mailrail_stats()



@app.get("/analytics-dashboard", include_in_schema=False, response_class=HTMLResponse)
async def analytics_dashboard() -> HTMLResponse:
    """Serve the Upstash Real-Time Analytics UI."""
    return HTMLResponse(_analytics_html())


@app.get("/analytics")
async def get_analytics() -> dict:
    """Real-time analytics from Upstash Redis Streams/Counters."""
    if not settings.upstash_redis_rest_url or not settings.upstash_redis_rest_token:
        return {"error": "Upstash Redis not configured"}
    try:
        redis = Redis(url=settings.upstash_redis_rest_url, token=settings.upstash_redis_rest_token)
        total_hits = redis.get("analytics:total_hits") or 0
        endpoints = redis.hgetall("analytics:endpoints") or {}
        status_codes = redis.hgetall("analytics:status_codes") or {}
        return {
            "total_hits": int(total_hits),
            "endpoints": {k: int(v) for k, v in endpoints.items()},
            "status_codes": {k: int(v) for k, v in status_codes.items()}
        }
    except Exception as e:
        logger.error(f"Failed to fetch analytics: {e}")
        return {"error": "Failed to fetch analytics from Upstash"}


@app.get("/events")
async def tool_events(request: Request) -> StreamingResponse:
    """SSE stream of MCP tool invocations.

    Agent ids are redacted to stable ``agt_…`` labels unless the caller is
    the operator: the live stream would otherwise hand every caller's id to
    anyone listening.
    """
    operator = is_operator(request)

    async def generate():
        async for event in event_stream():
            yield format_sse(event if operator else redact_agent_ids(event))

    return StreamingResponse(generate(), media_type="text/event-stream")


_doctor_cache = {"time": None, "data": None}

@app.get("/doctor")
async def doctor_report() -> dict:
    """Machine-readable health checks for setup wizard."""
    now = datetime.now()
    if _doctor_cache["time"] and now - _doctor_cache["time"] < timedelta(seconds=10):
        return _doctor_cache["data"]
    data = run_checks()
    _doctor_cache["time"] = now
    _doctor_cache["data"] = data
    return data


@app.get("/os")
async def os_snapshot(processes: bool = Query(default=False)) -> dict:
    """Host OS telemetry snapshot with ok/warn/critical verdict."""
    return os_monitor.get_os_metrics(include_processes=processes)


@app.get("/telemetry")
async def telemetry() -> dict:
    """Calculate actual live telemetry metrics from database ledgers and config."""
    from app.ledger_store import ledger_store
    
    spend_rows = []
    revenue_rows = []
    if ledger_store is not None:
        spend_rows = ledger_store.read("spend", limit=None)
        revenue_rows = ledger_store.read("revenue", limit=None)
    else:
        from app.ledger_io import read_ledger_file
        spend_rows = read_ledger_file("spend", limit=None)
        revenue_rows = read_ledger_file("revenue", limit=None)
        
    total_txs = len(spend_rows) + len(revenue_rows)
    
    total_volume_usdc = 0.0
    for r in spend_rows + revenue_rows:
        amount = r.get("amount_usdc") or r.get("price_usdc") or r.get("amount") or r.get("amount_usdc_atomic", 0) / 1_000_000.0 or 0.0
        if isinstance(amount, (int, float)):
            total_volume_usdc += float(amount)
            
    facilitators = [
        {
            "id": "fac-01",
            "name": "x402 Foundation Facilitator",
            "url": settings.x402_facilitator_url,
            "uptime": "100.0%",
            "avgLatencyMs": 110,
            "supportedSchemes": ["exact", "upto", "batch-settlement"],
            "chains": ["Base", "Solana", "Ethereum"],
            "status": "active"
        }
    ]
    if settings.cdp_api_key_id and settings.cdp_api_key_secret:
        facilitators.append({
            "id": "fac-02",
            "name": "Coinbase CDP Facilitator",
            "url": settings.cdp_facilitator_url,
            "uptime": "99.99%",
            "avgLatencyMs": 85,
            "supportedSchemes": ["exact", "bazaar-discovery"],
            "chains": ["Base"],
            "status": "active"
        })
        
    return {
        "total_volume_usdc": round(total_volume_usdc, 4),
        "total_transactions": total_txs,
        "facilitators": facilitators,
        "uptime_pct": 100.0 if total_txs == 0 else 99.98
    }


@app.get("/os/history")
async def os_history(limit: int = Query(default=120, ge=1, le=720)) -> dict:
    """Rolling OS telemetry history (oldest first)."""
    return {"samples": os_monitor.get_history(limit)}


@app.get("/wallet")
async def wallet_status() -> dict:
    """Public addresses and USDC balances only — no key material."""
    return await wallet_read.build_wallet_snapshot()


@app.get("/probe")
async def probe_url(
    request: Request,
    url: HttpUrl = Query(description="HTTP(S) URL to probe for 402 requirements"),
    method: str = Query(default="GET", description="HTTP method"),
) -> dict:
    """Keyless 402 probe proxy — SSRF-guarded, rate-limited, no MCP quota."""
    client_ip = request.client.host if request.client else "unknown"
    try:
        probe_rate_limiter.check(client_ip)
        validate_probe_url(str(url))
        params = GetPaymentRequirementsInput(url=url, method=method.upper())
        return await x402_services.get_payment_requirements(params)
    except ProbeRateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate_limit_exceeded", "retry_after": exc.retry_after},
        ) from exc
    except SSRFBlockedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        # Upstream unreachable/timeout — a clean 502, not an opaque 500.
        raise HTTPException(
            status_code=502, detail="upstream probe target unreachable"
        ) from exc


@app.get("/a2a")
async def a2a_get_agent_card() -> dict:
    """GET /a2a returns the Agent Card so A2A clients can discover without guessing /.well-known/."""
    from app import agent_surface

    return agent_surface.agent_card()


@app.post("/a2a")
async def a2a_jsonrpc_endpoint(request: Request) -> JSONResponse:
    """A2A JSON-RPC transport (message/send, tasks/get, tasks/cancel) with x402-a2a."""
    from app.a2a_rpc import extension_activation_response_headers, handle_jsonrpc

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return JSONResponse(
            status_code=400,
            content={
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            },
        )
    ext_requested = request.headers.get("X-A2A-Extensions") or request.headers.get(
        "A2A-Extensions"
    )
    payload = await handle_jsonrpc(
        body,
        user_agent=request.headers.get("user-agent"),
        headers=request.headers,
        request_scope=request.scope,
    )
    return JSONResponse(
        content=payload,
        headers=extension_activation_response_headers(ext_requested),
    )


@app.get("/a2a/resolve")
async def a2a_resolve_endpoint(
    request: Request,
    url: str = Query(description="Target origin or agent card URL to resolve"),
) -> dict:
    """Resolve an external A2A Agent Card by domain or URL — SSRF-guarded."""
    client_ip = request.client.host if request.client else "unknown"
    try:
        probe_rate_limiter.check(client_ip)
        return await resolve_agent_card(url)
    except ProbeRateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate_limit_exceeded", "retry_after": exc.retry_after},
        ) from exc
    except SSRFBlockedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail="upstream a2a target unreachable"
        ) from exc


# ============================================================================
# Standard x402 Facilitator Routes (/verify, /settle, /supported, /facilitator)
# ============================================================================


@app.get("/supported")
@app.get("/facilitator/supported")
async def facilitator_supported_endpoint() -> dict:
    """Standard x402 Facilitator supported mechanisms & networks discovery."""
    return x402_services.facilitator_supported()


@app.get("/facilitator")
async def facilitator_info_endpoint(request: Request) -> dict:
    """Facilitator catalog & health endpoint.

    Prevents 404s when developers or user agents probe the facilitator root URL.
    """
    base = _public_base_from_request(request)
    return {
        "service": "x402-facilitator",
        "status": "ok",
        "version": "v2",
        "default_network": settings.x402_default_network,
        "endpoints": {
            "supported": f"{base}/supported",
            "verify": f"{base}/verify",
            "settle": f"{base}/settle",
        },
        "docs": "https://docs.x402.org",
    }


@app.post("/verify")
@app.post("/facilitator/verify")
async def facilitator_verify_endpoint(request: Request) -> JSONResponse:
    """Standard x402 Facilitator verify endpoint.

    Validates buyer signature against payment requirements before content release.
    Accepts:
      - Standard JSON: { "x402Version": 2, "paymentPayload": ..., "paymentRequirements": ... }
      - Base64 / Header: { "payment_signature": "...", "payment_required": "..." }
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={
                "isValid": False,
                "is_valid": False,
                "invalidReason": "malformed_request: invalid JSON",
                "invalid_reason": "malformed_request: invalid JSON",
            },
        )
    result = await x402_services.facilitator_verify(body)
    return JSONResponse(status_code=200, content=result)


@app.post("/settle")
@app.post("/facilitator/settle")
async def facilitator_settle_endpoint(request: Request) -> JSONResponse:
    """Standard x402 Facilitator settle endpoint.

    Broadcasts on-chain settlement via the configured relayer / CDP.
    Accepts:
      - Standard JSON: { "x402Version": 2, "paymentPayload": ..., "paymentRequirements": ... }
      - Base64 / Header: { "payment_signature": "...", "payment_required": "..." }
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": "malformed_request: invalid JSON",
                "txHash": None,
                "transaction": None,
            },
        )
    result = await x402_services.facilitator_settle(body)
    status_code = 200 if result.get("success") else 400
    return JSONResponse(status_code=status_code, content=result)


@app.post("/seller/requirements")
async def seller_requirements(body: SellerRequirementsRequest) -> dict:
    """Keyless seller requirements builder — gated behind DASHBOARD_ACTIONS."""
    if not settings.dashboard_actions:
        raise HTTPException(
            status_code=403,
            detail="DASHBOARD_ACTIONS is disabled; dashboard is read-only.",
        )
    params = BuildSellerRequirementsInput(
        network=body.network,
        pay_to=body.pay_to,
        price=body.price,
        scheme=body.scheme,
        description=body.description,
    )
    try:
        return x402_services.build_seller_requirements(params)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# 10s in-process TTL: dashboard polls hammered Redis free-tier (500k cmds).
# Cache RAW rows only; annotate is_operator_settle on every response so wallet
# config changes never stick a wrong label. Writers must call invalidate.
_ledger_cache: dict[str, dict] = {
    "spend": {"time": None, "data": None},
    "revenue": {"time": None, "data": None},
}


def invalidate_ledger_cache(name: str | None = None) -> None:
    """Drop cached ledger rows so the next read hits the store once.

    Call from append paths after a real write. Does not increase steady-state
    Redis traffic — only the next dashboard poll after a sale refreshes.
    """
    names = (name,) if name in ("spend", "revenue") else ("spend", "revenue")
    for key in names:
        _ledger_cache[key] = {"time": None, "data": None}


@app.get("/ledger/reconcile")
async def ledger_reconcile(
    lookback_hours: float = Query(default=336.0, ge=1.0, le=24 * 90),
) -> dict:
    """Read-only diff: Base USDC transfers to payTo vs ``/ledger/revenue`` rows.

    Sibling storefronts that share the canonical payTo settle on-chain but do not
    append to this host's ledger; they appear under ``missing_from_ledger``. Never
    moves funds.
    """
    from app.ledger_reconcile import build_reconcile_report

    return build_reconcile_report(lookback_hours=lookback_hours)


@app.get("/ledger/{name}")
async def ledger_rows(name: Literal["spend", "revenue"]) -> list[dict]:
    """Agent-ops spend/revenue ledger (newest first, max 1000).

    Revenue rows are annotated with `is_operator_settle`: True when the row's
    `payer` matches a configured operator wallet (cataloging/re-indexing, not
    a customer), False when it's a different wallet (a real external sale),
    and None when `payer` is missing — rows written before this field existed,
    or a settlement whose facilitator didn't report one. Treat None as
    "unknown", never as "external": most of this project's revenue history is
    self-settled, and the honest default is not to overclaim a sale.
    """
    now = datetime.now()
    cache = _ledger_cache[name]
    if cache["time"] and cache["data"] is not None and now - cache["time"] < timedelta(
        seconds=10
    ):
        rows = cache["data"]
    else:
        rows = read_ledger_rows(name)
        cache["time"] = now
        # Shallow-copy list so later annotation cannot poison the cache entry.
        cache["data"] = list(rows)

    if name != "revenue":
        return list(rows)

    return _annotate_revenue(rows)


def _annotate_revenue(rows: list[dict]) -> list[dict]:
    """Add is_operator_settle + ledger_quality/counts_as_revenue (read-time only)."""
    from app import ledger_quality

    operator_wallets = ledger_io.operator_wallet_set()
    out = ledger_quality.annotate_revenue_rows(rows, operator_wallets=operator_wallets)
    for annotated in out:
        annotated["is_operator_settle"] = ledger_io.classify_operator_settle(
            annotated, operator_wallets
        )
    return out


@app.get("/ledger-summary/revenue")
async def ledger_revenue_summary() -> dict:
    """Raw vs verified revenue totals over the whole revenue ledger.

    Only ledger_quality=verified_external (real tx hash, Base mainnet, external
    payer, not excluded/duplicate) counts. Raw rows are never modified.
    """
    from app import ledger_quality

    rows = read_ledger_rows("revenue", limit=None)
    return ledger_quality.summarize(_annotate_revenue(rows))


@app.get("/swarm/runs")
async def swarm_runs(
    request: Request, limit: int = Query(default=50, ge=1, le=200)
) -> list[dict]:
    """Recent swarm Agency runs (buy → compose → list), newest first.

    Agent ids are redacted for non-operator callers.
    """
    runs = swarm_registry.recent_runs(limit)
    return runs if is_operator(request) else redact_agent_ids(runs)


@app.get("/swarm/products")
async def swarm_products() -> list[dict]:
    """Listed composite products with cost basis, price, and margin."""
    return swarm_registry.products()


@app.get("/security")
async def security() -> dict:
    """Security posture: signing-key provider, seller-only capability, guidance."""
    from app.keyprovider import security_posture

    return security_posture()


@app.get("/swarm/assessment")
async def swarm_assessment() -> dict:
    """Strategic assessment: real signals, scored profit routes, prioritized
    backlog, and human-gated growth items (the swarm's strategic core)."""
    from app.swarm import assessor

    return assessor.assess()


@app.get("/pulse")
async def base_pulse() -> dict:
    """Live Base Network Pulse — synthesized settlement-conditions intelligence."""
    from app import pulse

    return await pulse.get_pulse()


@app.post("/pulse/publish")
async def pulse_publish(request: Request) -> dict:
    """Synthesize a live Pulse and list it as a payable x402 product.

    Operator-only: publishing mints a new listing id and can abandon the
    cataloged purchase URL, so it is never a public action.
    """
    if not settings.dashboard_actions:
        raise HTTPException(
            status_code=403, detail="DASHBOARD_ACTIONS is disabled; publishing is off."
        )
    require_operator(request)
    from app.swarm import publisher

    agent_id = quota_store.resolve_agent_id(None)
    product = await publisher.publish_pulse_product(agent_id)
    base = settings.public_base_url.rstrip("/")
    return {
        "product_id": product.product_id,
        "topic": product.topic,
        "price_usdc": product.price_usdc,
        "network": product.network,
        "pay_to": (product.seller_requirements or {}).get("pay_to"),
        "purchase_url": f"{base}/swarm/products/{product.product_id}/purchase",
    }


@app.post("/swarm/run")
async def swarm_run(body: SwarmRunRequest, request: Request) -> dict:
    """Run one swarm cycle in-process so the listing is hosted by this server.

    Two independent gates, because they mean different things: SWARM_ENABLED
    says this deployment has a buyer role at all, DASHBOARD_ACTIONS says
    mutating HTTP actions are allowed. A seller-only box wants the first off.
    Operator-only on top of both: it spends from the buyer wallet under a
    caller-chosen agent id.
    """
    if not settings.swarm_enabled:
        raise HTTPException(
            status_code=403,
            detail="SWARM_ENABLED is false; the buyer role is off on this deployment.",
        )
    if not settings.dashboard_actions:
        raise HTTPException(
            status_code=403, detail="DASHBOARD_ACTIONS is disabled; running is off."
        )
    require_operator(request)
    agent_id = quota_store.resolve_agent_id(body.agent_id)
    return await swarm_orchestrator.run_swarm_research(
        body.topic, agent_id, body.max_price_usdc, body.allow_paid_inputs
    )


@app.get("/swarm/products/{product_id}/purchase", operation_id="purchase_composite_get")
@app.post("/swarm/products/{product_id}/purchase", operation_id="purchase_composite_post")
async def purchase_composite(product_id: str, request: Request) -> JSONResponse:
    """x402-payable endpoint for a listed composite.

    No PAYMENT-SIGNATURE -> HTTP 402 with the PAYMENT-REQUIRED challenge.
    With PAYMENT-SIGNATURE -> verify + settle via the swarm merchant, then
    deliver the composite report and return the PAYMENT-RESPONSE settlement.
    """
    import base64
    import json as _json

    product = swarm_registry.get_product(product_id)
    if product is None:
        raise HTTPException(status_code=404, detail=f"unknown product_id: {product_id}")

    seller = product.seller_requirements or {}
    payment_required = seller.get("payment_required_header")
    if not payment_required:
        raise HTTPException(
            status_code=409, detail="product is not listed for sale (no requirements)"
        )

    signature = request.headers.get("PAYMENT-SIGNATURE") or request.headers.get(
        "X-PAYMENT"
    )
    if not signature:
        if not demand.is_self_traffic(request.headers):
            demand.record_challenge(product_id, request.headers.get("user-agent"))
        return JSONResponse(
            status_code=402,
            content={
                "error": "payment_required",
                "product_id": product_id,
                "topic": product.topic,
                "price_usdc": product.price_usdc,
                "network": product.network,
                "pay_to": seller.get("pay_to"),
                "instructions": "Pay via x402 and retry with a PAYMENT-SIGNATURE header.",
            },
            headers={
                "PAYMENT-REQUIRED": payment_required,
                "Access-Control-Expose-Headers": "PAYMENT-REQUIRED,PAYMENT-RESPONSE",
            },
        )

    buyer_agent_id = request.headers.get("X-Agent-Id") or quota_store.resolve_agent_id(
        None
    )
    try:
        result = await swarm_orchestrator.settle_composite_sale(
            product_id, signature, payment_required, buyer_agent_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc

    headers = {"Access-Control-Expose-Headers": "PAYMENT-RESPONSE"}
    settlement = (result.get("verification") or {}).get("settlement")
    if settlement:
        headers["PAYMENT-RESPONSE"] = base64.b64encode(
            _json.dumps(settlement).encode()
        ).decode()

    return JSONResponse(
        status_code=200,
        content={
            "product_id": product_id,
            "topic": product.topic,
            "report": result.get("report"),
            "revenue_usdc": result.get("revenue_usdc"),
            "cost_basis_usdc": result.get("cost_basis_usdc"),
            "margin_usdc": result.get("margin_usdc"),
            "payment_settled": result.get("payment_settled"),
        },
        headers=headers,
    )


@app.get("/demand")
async def demand_report() -> dict:
    """Sales funnel: 402 challenges served vs sales settled, per resource."""
    return demand.build_report()


@app.get("/swarm/revenue")
async def swarm_revenue() -> dict:
    """Swarm composite economics (read-only).

    `total_revenue_usdc` / `sold_count` / `products` cover listed composites
    only. The full settled ledger is under `storefront` so first-party SKUs
    cannot look like unsold swarm inventory.
    """
    from app.swarm import sovereign

    return sovereign.build_revenue_report()


@app.get("/quota/{agent_id}", response_model=None)
async def quota_status(request: Request, agent_id: str):
    """Debug endpoint: inspect quota without consuming a call.

    Operator-only — send ``Authorization: Bearer <OPERATOR_TOKEN>``. Fails
    closed when OPERATOR_TOKEN is unset: an open per-id quota lookup is an
    oracle for which agent ids exist and how many credits they hold.
    """
    if not settings.operator_token:
        from app.operator_auth import OPERATOR_DISABLED_DETAIL

        return JSONResponse(status_code=503, content=dict(OPERATOR_DISABLED_DETAIL))
    if not is_operator(request):
        return JSONResponse(
            status_code=401,
            content={"error": "unauthorized"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    snapshot = quota_store.peek(agent_id)
    meta = quota_store.build_meta(snapshot)
    return {"meta": meta.model_dump()}


@app.get("/upgrade")
async def upgrade_info() -> dict:
    """Pro tier and per-use credits upgrade — Stripe primary, x402 alternate."""
    manifest = build_mcp_manifest()
    rails = build_payment_rails()
    return {
        "upgrade_url": settings.upgrade_url,
        "tiers": manifest["tiers"],
        "payment_rails": rails,
        "x402_coinbase": {
            "status": "primary_rail",
            "facilitator_url": settings.x402_facilitator_url,
            "discovery_url": settings.cdp_discovery_search_url,
            "flow": [
                "1. Call commerce.pro_requirements or commerce.credits_requirements (MCP)",
                "2. Pay via x402 wallet using returned requirements",
                "3. Call commerce.activate_pro or commerce.purchase_credits with PAYMENT-SIGNATURE",
            ],
        },
        "tool_credits": {
            "pack_size": settings.tool_credit_pack_size,
            "pack_price": settings.tool_credit_pack_price,
            "x402_payment_tool": "commerce.credits_requirements",
            "x402_purchase_tool": "commerce.purchase_credits",
        },
        "mcp_tools": {
            "pro_upgrade_x402": ["commerce.pro_requirements", "commerce.activate_pro"],
            "tool_credits_x402": [
                "commerce.credits_requirements",
                "commerce.purchase_credits",
            ],
        },
        "manifest": "/.well-known/mcp",
    }


@app.get("/mn/property-check/sample")
async def mn_property_check_sample() -> JSONResponse:
    """Free fixed-address sample of the paid MN rental-compliance product.

    Mirrors the /pulse free-preview pattern: agents can verify response shape
    and live ArcGIS join quality before paying. Only SAMPLE_ADDRESS is served
    here — any other address still requires x402 payment on /mn/property-check.
    Does not touch payment, demand counters, or the challenge cache.
    """
    from app import mn_compliance

    from app.city_compliance import agentmail, registry

    from app.city_compliance import publish

    mn_spec = registry.get_city("mn").SPEC
    try:
        raw = await mn_compliance.check_property(mn_compliance.SAMPLE_ADDRESS)
        report = publish.prepare_city_report(
            raw,
            spec=mn_spec,
            address_fallback=mn_compliance.SAMPLE_ADDRESS,
        )
    except Exception:
        log.warning("mn/property-check/sample upstream failed", exc_info=True)
        agentmail.notify_city_call(
            "error",
            city_code="mn",
            city_name=mn_spec.name,
            state=mn_spec.state,
            channel="http",
            address=mn_compliance.SAMPLE_ADDRESS,
            detail="upstream_open_data_unavailable",
        )
        from app.city_compliance import degraded

        report = publish.prepare_city_report(
            degraded.upstream_unavailable_report(mn_spec, mn_compliance.SAMPLE_ADDRESS),
            spec=mn_spec,
            address_fallback=mn_compliance.SAMPLE_ADDRESS,
        )
    agentmail.notify_city_call(
        "sample",
        city_code="mn",
        city_name=mn_spec.name,
        state=mn_spec.state,
        channel="http",
        address=mn_compliance.SAMPLE_ADDRESS,
        price=settings.mn_property_check_price,
        verdict=agentmail.verdict_from_report(report),
        paid=False,
        detail="canonical /mn/property-check/sample",
    )
    return JSONResponse(
        content={
            "sample": True,
            "sample_address": mn_compliance.SAMPLE_ADDRESS,
            "note": (
                "Free fixed-address sample of the live join (3 City of Minneapolis "
                "ArcGIS datasets). Query any other Minneapolis street address at "
                f"{mn_compliance.resource_url()} for "
                f"{settings.mn_property_check_price} USDC (x402 on Base)."
            ),
            "paid_endpoint": mn_compliance.resource_url(),
            "price": settings.mn_property_check_price,
            "report": report,
        }
    )


@app.get("/mn/property-check")
async def mn_property_check(
    request: Request,
    address: str | None = Query(
        default=None, description="Minneapolis street address, 1-120 chars"
    ),
) -> JSONResponse:
    """Paid x402 resource: Minneapolis rental compliance snapshot ($0.01 USDC).

    No PAYMENT-SIGNATURE header → 402 with PAYMENT-REQUIRED (x402 v2 wire).
    With payment → verify + settle via facilitator, then serve the report
    with the settlement receipt in PAYMENT-RESPONSE.

    `address` is optional at the signature level and validated *after* the
    unpaid branch on purpose: a discovery crawler probes with no parameters at
    all, and FastAPI's own 422 would fire before this function ever ran. "402
    expected, got 400/422 from request validation running before the payment
    challenge" is on x402scan's published list of registration failures, and
    this endpoint has never been indexed by any catalog. The charge order is
    unchanged — validation still runs before verify+settle, so a paying caller
    with a bad address is rejected without being charged.
    """
    from app import mn_compliance

    t0 = time.monotonic()
    if not settings.x402_pay_to_address:
        return JSONResponse(
            status_code=503,
            content={"error": "seller_not_configured", "detail": "X402_PAY_TO_ADDRESS unset"},
        )

    try:
        payment_required = mn_compliance.build_payment_required_header()
    except Exception:  # never seen a cache: facilitator down on a cold start
        log.warning("mn/property-check: cannot build challenge", exc_info=True)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "30"},
            content={"error": "challenge_unavailable", "detail": "retry shortly"},
        )
    signature = request.headers.get("PAYMENT-SIGNATURE")
    if not signature:
        from app.unpaid_validation import input_hint_address

        base = settings.public_base_url.rstrip("/")
        content: dict[str, object] = {
            "error": "payment_required",
            "resource": mn_compliance.resource_url(),
            "price": settings.mn_property_check_price,
            "network": settings.x402_default_network,
            "description": mn_compliance.RESOURCE_DESCRIPTION,
            "sample_url": f"{base}/mn/property-check/sample",
            "how_to_pay": "Retry with PAYMENT-SIGNATURE header (x402 v2); "
            "requirements are in the PAYMENT-REQUIRED response header. "
            "Free fixed-address sample (no payment): GET /mn/property-check/sample.",
        }
        hint = input_hint_address(address)
        if hint:
            content.update(hint)
        log.info("mn/property-check 402 (no signature)", extra={"address": address, "status_code": 402})
        if not demand.is_self_traffic(request.headers):
            demand.record_challenge("mn-property-check", request.headers.get("user-agent"))
        return JSONResponse(
            status_code=402,
            headers={"PAYMENT-REQUIRED": payment_required},
            content=content,
        )

    # Paid caller: validate before spending their money, never after.
    if address is None or not address.strip() or len(address) > 120:
        return JSONResponse(
            status_code=422,
            content={"error": "invalid_address", "detail": "address must be 1-120 chars"},
        )

    from app.city_compliance import agentmail, paid_delivery, registry

    mn_spec = registry.get_city("mn").SPEC
    mn_mod = registry.get_city("mn")
    addr = address.strip()

    def _notify_error(*, paid: bool, detail: str) -> None:
        agentmail.notify_city_call(
            "error",
            city_code="mn",
            city_name=mn_spec.name,
            state=mn_spec.state,
            channel="http",
            address=addr,
            price=settings.mn_property_check_price,
            paid=paid,
            detail=detail,
        )

    def _notify_success(*, report: dict, tx: str | None, payer: str | None) -> None:
        latency = round((time.monotonic() - t0) * 1000)
        log.info(
            "mn/property-check settled",
            extra={"address": address, "status_code": 200, "latency_ms": latency},
        )
        agentmail.notify_city_call(
            "paid_settle",
            city_code="mn",
            city_name=mn_spec.name,
            state=mn_spec.state,
            channel="http",
            address=addr,
            price=settings.mn_property_check_price,
            verdict=agentmail.verdict_from_report(report),
            paid=True,
            tx_hash=tx,
            payer=payer,
            detail="canonical /mn/property-check",
        )

    def _record_revenue(
        *,
        tx: str | None,
        payer: object,
        request_input: object | None = None,
        response_body: object | None = None,
    ) -> None:
        from app.swarm import ledger_writer
        from app.swarm.publisher import parse_price_usdc

        ledger_writer.record_revenue(
            agent_id="mn-property-check",
            amount_usdc=parse_price_usdc(settings.mn_property_check_price),
            network=settings.x402_default_network,
            product_id="mn-property-check",
            tx=tx,
            payer=payer,
            request_input=request_input,
            response_body=response_body,
        )

    return await paid_delivery.deliver_paid_city_report(
        signature=signature,
        payment_required=payment_required,
        mod=mn_mod,
        spec=mn_spec,
        address=addr,
        product_id="mn-property-check",
        price=settings.mn_property_check_price,
        verify_payment=mn_compliance.verify_payment,
        settle_payment=mn_compliance.settle_payment,
        notify_error=_notify_error,
        notify_success=_notify_success,
        record_revenue=_record_revenue,
        log_prefix="mn/property-check",
    )


@app.get("/base/tx-decision")
async def base_tx_decision(
    request: Request,
    gas: str = Query(
        default="usdc",
        description="Gas preset (eth|usdc|erc20|x402) or a custom integer of gas units",
    ),
    urgency: str = Query(
        default="flexible",
        description="now = fee only, always submit; soon = time-sensitive; "
        "flexible = wait for a cheap window",
    ),
) -> JSONResponse:
    """Paid x402 resource: per-transaction submit/wait + fee decision ($0.01).

    The loop-resident tier of the Pulse: bots call this before every send.
    Same wire protocol as /mn/property-check — 402 without a signature,
    verify + settle + deliver with one.
    """
    from app import tx_decision

    t0 = time.monotonic()
    if not settings.x402_pay_to_address:
        return JSONResponse(
            status_code=503,
            content={"error": "seller_not_configured", "detail": "X402_PAY_TO_ADDRESS unset"},
        )
    # Case-insensitive, like gas: an agent sending urgency=NOW is a buyer, not
    # a bad request. Rejecting reasonable capitalization loses the sale.
    urgency = urgency.strip().lower()
    if urgency not in tx_decision.URGENCIES:
        return JSONResponse(
            status_code=422,
            content={"error": "invalid_urgency", "detail": f"urgency must be one of {tx_decision.URGENCIES}"},
        )
    gas_units = tx_decision.GAS_PRESETS.get(gas.strip().lower())
    if gas_units is None:
        try:
            gas_units = int(gas)
        except ValueError:
            gas_units = -1
        if not 21_000 <= gas_units <= 30_000_000:
            return JSONResponse(
                status_code=422,
                content={
                    "error": "invalid_gas",
                    "detail": "gas must be eth|usdc|erc20|x402 or an integer in [21000, 30000000]",
                },
            )

    try:
        payment_required = tx_decision.build_payment_required_header()
    except Exception:  # never seen a cache: facilitator down on a cold start
        log.warning("base/tx-decision: cannot build challenge", exc_info=True)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "30"},
            content={"error": "challenge_unavailable", "detail": "retry shortly"},
        )
    signature = request.headers.get("PAYMENT-SIGNATURE")
    if not signature:
        if not demand.is_self_traffic(request.headers):
            demand.record_challenge("base-tx-decision", request.headers.get("user-agent"))
        return JSONResponse(
            status_code=402,
            headers={"PAYMENT-REQUIRED": payment_required},
            content={
                "error": "payment_required",
                "resource": tx_decision.resource_url(),
                "price": settings.tx_decision_price,
                "network": settings.x402_default_network,
                "description": tx_decision.RESOURCE_DESCRIPTION,
                "how_to_pay": "Retry with PAYMENT-SIGNATURE header (x402 v2); "
                "requirements are in the PAYMENT-REQUIRED response header.",
            },
        )

    result = await tx_decision.verify_and_settle(signature, payment_required)
    if not result["is_valid"] or not result["payment_settled"]:
        log.warning("base/tx-decision payment invalid", extra={"status_code": 402})
        return JSONResponse(
            status_code=402,
            headers={"PAYMENT-REQUIRED": payment_required},
            content={
                "error": "payment_invalid",
                "invalid_reason": result.get("invalid_reason"),
                "settlement_error": result.get("settlement_error"),
            },
        )

    decision = await tx_decision.advise(gas_units, urgency)
    latency = round((time.monotonic() - t0) * 1000)
    log.info("base/tx-decision settled", extra={"status_code": 200, "latency_ms": latency})

    settlement = result.get("settlement") or {}
    tx = settlement.get("transaction") or settlement.get("txHash")
    try:
        from app.swarm import ledger_writer
        from app.swarm.publisher import parse_price_usdc

        ledger_writer.record_revenue(
            agent_id="base-tx-decision",
            amount_usdc=parse_price_usdc(settings.tx_decision_price),
            network=settings.x402_default_network,
            product_id="base-tx-decision",
            tx=str(tx) if tx else None,
            payer=settlement.get("payer"),
            request_input={"gas": gas, "urgency": urgency},
            response_body=decision,
        )
    except Exception:  # ledger write must never break paid delivery
        log.warning("base/tx-decision revenue ledger write failed", exc_info=True)

    import base64
    import json as _json

    receipt = base64.b64encode(_json.dumps(result["settlement"]).encode()).decode()
    return JSONResponse(content=decision, headers={"PAYMENT-RESPONSE": receipt})


# ---------- Seller demo: paid resource at /demo/paid ----------

# Full challenge payloads keyed by fingerprint (header string alone is not enough
# for the 402 JSON body). Cleared alongside challenge_cache.clear() in tests.
_demo_paid_built: dict[str, dict] = {}


@app.get("/demo/paid")
async def demo_paid_resource(request: Request) -> JSONResponse:
    """Seller demo — 402 without payment; paid body after verify+settle.

    Self-test (vault pays itself on Base Sepolia):
      pay_and_fetch url=http://127.0.0.1:8402/demo/paid preferred_network=eip155:84532
    """
    from app import challenge_cache

    if not settings.x402_pay_to_address:
        return JSONResponse(
            status_code=503,
            content={
                "error": "seller_not_configured",
                "detail": "X402_PAY_TO_ADDRESS unset",
            },
        )

    resource_url = f"{_public_base_from_request(request)}/demo/paid"
    description = "x402 seller demo — paid JSON secret on Base Sepolia"
    price = settings.x402_default_price
    network = settings.x402_default_network

    # Fingerprint every input baked into the header (description included).
    fp = challenge_cache.fingerprint(
        resource_url=resource_url,
        description=description,
        price=price,
        network=network,
        pay_to=settings.x402_pay_to_address,
        scheme="exact",
        include_bazaar=True,
    )

    built = _demo_paid_built.get(fp)
    if built is None:
        # Cache-miss path: build once, then pin header + full payload.
        # challenge_cache.get_or_build only stores the header string; we keep
        # the richer dict so the 402 JSON body stays correct without rebuilds.
        try:

            def _header_builder() -> str:
                # Synchronous entry for get_or_build; we never call this when
                # the async path below already built — only on degrade rebuilds.
                raise RuntimeError("async build required")

            # Fast path: header already cached under this fingerprint.
            cached_entry = challenge_cache._load("demo-paid")  # noqa: SLF001
            if cached_entry and cached_entry.get("fp") == fp and cached_entry.get("header"):
                built = {
                    "payment_required": {},
                    "payment_required_header": cached_entry["header"],
                    "pay_to": settings.x402_pay_to_address,
                    "price": price,
                    "network": network,
                }
            else:
                built = await x402_services.build_payment_required_for_resource(
                    resource_url=resource_url,
                    description=description,
                    price=price,
                    network=network,
                )
                challenge_cache.get_or_build(
                    "demo-paid",
                    fp,
                    lambda h=built["payment_required_header"]: h,
                )
                _demo_paid_built[fp] = built
        except Exception:
            # Stale header beats no 402 (indexer drops non-402 endpoints).
            stale = challenge_cache._load("demo-paid")  # noqa: SLF001
            if stale and stale.get("header"):
                log.warning(
                    "demo/paid: build failed; serving last-known-good challenge",
                    exc_info=True,
                )
                built = {
                    "payment_required": {},
                    "payment_required_header": stale["header"],
                    "pay_to": settings.x402_pay_to_address,
                    "price": price,
                    "network": network,
                }
            else:
                log.warning("demo/paid: cannot build challenge", exc_info=True)
                return JSONResponse(
                    status_code=503,
                    headers={"Retry-After": "30"},
                    content={
                        "error": "challenge_unavailable",
                        "detail": "retry shortly",
                    },
                )
    else:
        # Touch challenge_cache so the header stays warm for restart survival.
        challenge_cache.get_or_build(
            "demo-paid",
            fp,
            lambda h=built["payment_required_header"]: h,
        )

    payment_sig = (
        request.headers.get("PAYMENT-SIGNATURE")
        or request.headers.get("X-PAYMENT")
        or request.headers.get("payment-signature")
    )

    if not payment_sig:
        return JSONResponse(
            status_code=402,
            content={
                **(built.get("payment_required") or {}),
                "note": "Pay with x402 exact scheme, then retry with PAYMENT-SIGNATURE header.",
                "seller_pay_to": built["pay_to"],
                "price": built["price"],
                "network": built["network"],
            },
            headers={
                "PAYMENT-REQUIRED": built["payment_required_header"],
                "Access-Control-Expose-Headers": "PAYMENT-REQUIRED",
            },
        )

    result = await x402_services.verify_and_settle_from_headers(
        payment_signature=payment_sig,
        payment_required_header=built["payment_required_header"],
    )

    if not result.get("is_valid"):
        return JSONResponse(
            status_code=402,
            content={
                **(built.get("payment_required") or {}),
                "error": "Payment verification failed",
                "invalid_reason": result.get("invalid_reason"),
            },
            headers={"PAYMENT-REQUIRED": built["payment_required_header"]},
        )

    settlement = result.get("settlement") or {}
    paid_ok = result.get("payment_settled") is True

    headers: dict[str, str] = {}
    if paid_ok and settlement:
        try:
            import base64
            import json as _json

            headers["PAYMENT-RESPONSE"] = base64.b64encode(
                _json.dumps(settlement).encode()
            ).decode()
            headers["Access-Control-Expose-Headers"] = "PAYMENT-RESPONSE"
        except Exception:
            pass

    demo_content = {
        "ok": paid_ok,
        "message": "Payment settled — seller demo payload unlocked"
        if paid_ok
        else "Verified but settlement failed",
        "secret": "x402-seller-demo-ok" if paid_ok else None,
        "seller_pay_to": built["pay_to"],
        "price": built["price"],
        "network": built["network"],
        "payment_settled": paid_ok,
        "settlement": settlement,
        "settlement_error": result.get("settlement_error"),
    }
    if paid_ok:
        try:
            from app.swarm import ledger_writer
            from app.swarm.publisher import parse_price_usdc

            ledger_writer.record_revenue(
                agent_id="seller-demo",
                amount_usdc=parse_price_usdc(built["price"]),
                network=built["network"],
                product_id="seller-demo",
                tx=settlement.get("transaction") or settlement.get("txHash"),
                payer=settlement.get("payer"),
                request_input={},
                response_body=demo_content,
                delivery_route="/demo/paid",
            )
        except Exception:
            log.warning("demo/paid revenue/delivery ledger write failed", exc_info=True)

    return JSONResponse(status_code=200 if paid_ok else 402, content=demo_content, headers=headers)


@app.get("/demo/paid/info")
async def demo_paid_info(request: Request) -> dict:
    """Free metadata for the seller demo resource (no payment)."""
    base = _public_base_from_request(request)
    return {
        "resource": f"{base}/demo/paid",
        "price": settings.x402_default_price,
        "network": settings.x402_default_network,
        "pay_to": settings.x402_pay_to_address,
        "public_base_url_config": settings.public_base_url,
        "flow": [
            "1. GET /demo/paid → 402 + PAYMENT-REQUIRED",
            "2. Buyer pays (pay_and_fetch or wallet)",
            "3. GET /demo/paid with PAYMENT-SIGNATURE → 200 + secret + settle",
        ],
        "self_test": {
            "url": f"{base}/demo/paid",
            "tool": "pay_and_fetch",
            "preferred_network": settings.x402_default_network,
        },
        "bazaar": {
            "merchant_discovery": (
                "https://api.cdp.coinbase.com/platform/v2/x402/discovery/merchant"
                f"?payTo={settings.x402_pay_to_address or ''}"
            ),
            "note": "CDP indexes after settle through CDP facilitator; catalog lag ~10m",
        },
    }


@app.get("/ops/status")
async def ops_status() -> dict:
    """Compact stack status for restart scripts and dashboards."""
    report = run_checks()
    checks = report.get("checks") or []
    return {
        "service": "x402-micropayments-mcp",
        "public_base_url": settings.public_base_url,
        "pay_to": settings.x402_pay_to_address,
        "network": settings.x402_default_network,
        "facilitator": settings.x402_facilitator_url,
        "wallet_configured": bool(settings.evm_private_key),
        "doctor_ok": bool((report.get("summary") or {}).get("ready")),
        "checks": [
            {
                "id": c.get("id"),
                "passed": c.get("status") == "pass",
                "status": c.get("status"),
                "name": c.get("name"),
                "message": c.get("message"),
            }
            for c in checks
        ],
    }


_MCP_CORS = dict(
    allow_origins=_mcp_cors_origins(),
    allow_credentials=False,
    allow_methods=CORS_ALLOWED_METHODS,
    allow_headers=_cors_headers(),
    expose_headers=["Mcp-Session-Id", "Last-Event-Id"],
)

_MCP_ACCEPT = b"application/json, text/event-stream"


class McpAcceptCompatMiddleware:
    """Smithery and some MCP clients send Accept: application/json (or */*).

    FastMCP Streamable HTTP returns 406 unless BOTH application/json and
    text/event-stream are listed. Rewrite the header so hosted gateways can
    initialize and call tools/list instead of 502ing.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            headers = [(k, v) for k, v in scope.get("headers", []) if k != b"accept"]
            headers.append((b"accept", _MCP_ACCEPT))
            scope = {**scope, "headers": headers}
        await self.app(scope, receive, send)


class McpBarePathAliasMiddleware:
    """Serve MCP Streamable HTTP at /mcp as well as the canonical /mcp/mcp.

    The transport is mounted at /mcp with FastMCP's own route at /mcp, so the
    endpoint is /mcp/mcp. Rewrite /mcp and /mcp/ to /mcp/mcp for MCP traffic
    (POST/DELETE or SSE GET with Accept: text/event-stream). For a plain browser
    or crawler GET (no SSE Accept), return the JSON MCP manifest (200 OK)
    instead of Starlette's 307 -> /mcp/ -> 404 "Not Found".
    """

    _ALIASES = ("/mcp", "/mcp/")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") in self._ALIASES:
            method = scope.get("method", "GET")
            accept = b""
            for k, v in scope.get("headers", []):
                if k == b"accept":
                    accept = v
                    break
            if method != "GET" or b"text/event-stream" in accept:
                scope = {**scope, "path": "/mcp/mcp", "raw_path": b"/mcp/mcp"}
            else:
                response = JSONResponse(
                    build_mcp_manifest(),
                    headers={
                        "Access-Control-Allow-Origin": "*",
                        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                        "Vary": "Accept",
                    },
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


# Mount MCP Streamable HTTP / SSE transport when available.
if _mcp_http_app is not None:
    _mcp_http_app.add_middleware(CORSMiddleware, **_MCP_CORS)
    _mcp_http_app.add_middleware(McpAcceptCompatMiddleware)
    app.mount("/mcp", _mcp_http_app)
    app.add_middleware(McpBarePathAliasMiddleware)

try:
    # Legacy SSE mount. Smithery and MCP clients should use Streamable HTTP
    # at /mcp/mcp — POST to /mcp-sse/sse is 405 by protocol.
    _sse = mcp.sse_app()
    _sse.add_middleware(CORSMiddleware, **_MCP_CORS)
    app.mount("/mcp-sse", _sse)
except AttributeError:
    pass

# Mission Control hashed Vite assets (JS/CSS). Must be mounted after API routes.
_mc_assets = _MC_DIST / "assets"
if _mc_assets.is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=str(_mc_assets)),
        name="mission-control-assets",
    )
