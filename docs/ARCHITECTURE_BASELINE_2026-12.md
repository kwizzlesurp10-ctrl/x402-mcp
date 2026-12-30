# `x402-mcp` Architecture Baseline, Inventory & Pre-Flight Invariants (2026-12)

**Audit Scope:** `kwizzlesurp10-ctrl/x402-mcp` pre-flight baseline prior to Prompt 1.2 (Dual-Rail Prepaid Session Channels) and Prompt 1.3 (OpenTelemetry GenAI Observability).
**Audit Date:** 2026-12-19
**Checked-out Commit (`HEAD` / `master`):** `b3f1cdd` (`Merge pull request #896 from kwizzlesurp10-ctrl/docs/readme-listed-directories`)
**Remote `origin/master` Delta:** 1 commit ahead (`a782d18`, PR #905 `docs: link GitHub Sponsors from the public README`).
**Active Open PR Context:** PR #951 (`feat/online-presence-enhancement`, head `b61204e`, state `OPEN`) proposes 11 file changes (+502/-28) including commit `37c66b9` (`security: reject non-canonical cashier challenges before settle`) and `c27908e` (`feat(presence): enhance landing SEO/badges, add discovery routes, fix CORS and metadata`). All file paths and line numbers below reference the checked-out `master` tree (`b3f1cdd`); PR #951 deltas are noted explicitly where relevant.
**Production Deployment:** Render web service `x402-mcp` (`plan: starter`, `region: oregon`, Docker runtime) at `https://x402-mcp.onrender.com` (`render.yaml:12-92`); Mission Control SPA embedded at `/dashboard` (`Dockerfile:5-34`) and also deployed separately on Vercel (`https://x402-mission-control.vercel.app`).

---

## 1. Repository Layout & Runtime Architecture

```text
x402-mcp/
├── app/                          # FastAPI + FastMCP Python backend (114 .py files)
│   ├── main.py                   # ASGI entrypoint, lifespan, middleware stack, core routes, /mcp & /mcp-sse mounts
│   ├── config.py                 # pydantic-settings Settings (107 env vars)
│   ├── mcp_server.py             # CompatibilityFastMCP (21 public tools, 3 prompts, 6 resources)
│   ├── tools_registry.py         # Canonical TOOL_SPECS (21 public tools + 3 operator-only MailRail names)
│   ├── x402_services.py          # Core x402 SDK wrapper: build_seller_requirements, verify/settle, facilitator proxy
│   ├── x402_middleware_pilot.py  # SDK PaymentMiddlewareASGI pilot (/pilot/ping, /base/finality-check)
│   ├── commerce.py               # InMemoryQuotaStore / RedisQuotaStore (tiers, monthly quota, per-min limits, credits)
│   ├── commerce_payment.py       # Server-authored commerce challenge cache & requirement validation
│   ├── mcp_payments.py           # x402.mcp.create_payment_wrapper seller gate for city.check
│   ├── mcp_x402_payment.py       # Native MCP _meta['x402/payment'] handler for commerce.* & x402.policy_check
│   ├── mcp_settlement_store.py   # Redis fenced-lock & result cache for MCP commerce settlements
│   ├── challenge_cache.py        # Redis/memory cache of static PAYMENT-REQUIRED headers (CHALLENGE_CACHE_VERSION=3)
│   ├── payment_rails.py          # Static metadata catalog of rails (stripe [legacy], x402_coinbase, x402_svm, mailrail)
│   ├── agent_surface.py          # Dynamic /.well-known/x402, agent-card.json, agents.json, funding.json, llms.txt
│   ├── manifest.py               # /.well-known/mcp manifest builder
│   ├── openapi_spec.py           # Discovery-tightened /openapi.json generator
│   ├── discovery_cors.py         # Public ACAO:* CORS middleware for discovery & paid catalog routes
│   ├── discovery_schemas.py      # Shared JSON Schemas for Bazaar & A2A skills
│   ├── a2a_rpc.py                # POST /a2a JSON-RPC 2.0 (message/send, tasks/get, tasks/cancel) + x402-a2a
│   ├── a2a_task_store.py         # Redis WATCH/MULTI CAS task persistence (7d TTL) / in-memory fallback
│   ├── a2a_fulfillment_lock.py   # Redis NX single-flight fulfillment lock (900s TTL)
│   ├── a2a_discovery.py          # External A2A agent card resolver (SSRF-guarded, 300s cache)
│   ├── city_compliance/          # US City Open-Data Compliance Network (20 registered: 17 public + 3 unpublished)
│   │   ├── routes.py             # /cities, /us/cities, /us/{city_code}/property-check[/sample]
│   │   ├── paid_delivery.py      # Verify -> fetch open data -> settle -> ledger -> MailRail pipeline
│   │   ├── gate.py               # Per-city challenge_cache & verify/settle wrappers
│   │   ├── registry.py           # City registry (mn, sea, nyc, chi, den, sf, lax, bos, phi, orl, nola, moco, gain, kc, atx, bna, sd + mia, atl, test)
│   │   ├── mcp_tools.py          # city.list, city.sample, city.check backing logic
│   │   ├── agentmail.py          # City MailRail notifications (batched size=2 on non-mock providers)
│   │   └── cities/*.py           # 20 city adapter modules (ArcGIS, Socrata, Carto, CKAN, synthetic test_city)
│   ├── mn_compliance.py          # Canonical Minneapolis ArcGIS 3-dataset join (/mn/property-check)
│   ├── diligence_pack.py / diligence_routes.py         # POST /tasks/us-rental-diligence ($1.50 batch pack)
│   ├── property_due_diligence_agent.py / _routes.py    # GET /agent/property-due-diligence ($0.01)
│   ├── policy_check.py / policy_check_routes.py        # POST /x402/policy-check ($0.01, flag-gated)
│   ├── tx_decision.py / pulse.py / finality_check.py   # Base RPC intelligence products
│   ├── swarm/                    # Multi-role composite research & resale (orchestrator, publisher, registry, ledger_writer, sovereign, assessor, policy, qma, roles)
│   ├── delivery_store.py / delivery_admin.py           # Per-tx delivery body archive + /admin/deliveries
│   ├── ledger_store.py / ledger_io.py / ledger_quality.py  # Spend/revenue ledgers (Redis lists or ledger/*.jsonl)
│   ├── demand.py                 # 402 challenge funnel counter (Redis hashes or memory)
│   ├── mailrail.py / mailrail_agent.py / mailrail_agentmail.py  # Outbound/inbound email & Svix webhook
│   ├── operator_auth.py          # Constant-time Bearer/X-Operator-Token auth + agent_id redaction
│   ├── probe_rate_limit.py / ssrf_guard.py             # 10 req/min/IP limiter & SSRF validator
│   ├── redis_client.py           # Shared sync redis.Redis client (2s connect/socket timeout)
│   ├── cdp_auth.py / cdp_jwt.py  # Ed25519 JWT signing for Coinbase CDP facilitator
│   ├── x402_latency.py / ops_events.py / os_monitor.py / logging_config.py  # Telemetry, SSE events, OS metrics, JSON logging
│   ├── adapters/                 # Cross-protocol adapters (nevermined_adapter.py, olas_mech_adapter.py)
│   └── static/                   # a2a_marketplace/index.html (GET /) & mission_control/ (GET /dashboard)
├── dashboard/                    # React + Vite + TypeScript Mission Control SPA (x402-mission-control)
│   └── src/types/api.ts          # Frontend API TypeScript contract
├── desktop-admin/                # Electron + Vite + React desktop operator app
├── scripts/                      # Change-control, sale-watch, Bazaar validation, settlement helpers
├── tests/                        # 118 pytest test modules + hermetic conftest.py mock backend
├── .github/workflows/            # 8 GitHub Actions workflows (ci, add-only, monitors, watchers, MCP publish)
├── Dockerfile / render.yaml / vercel.json / server.json / pyproject.toml / requirements.txt
```

### ASGI Middleware Execution Order (`app/main.py`)

Verified live via `app.user_middleware` (index `0` = outermost, runs first on request / last on response):

| Order | Middleware Class | Source | Scope / Notes |
|---:|---|---|---|
| 0 | `McpBarePathAliasMiddleware` | `app/main.py:2338-2367` | Rewrites `/mcp` & `/mcp/` to `/mcp/mcp` for non-GET or SSE `Accept`; serves MCP JSON manifest on plain GET. |
| 1 | `_InstrumentedPaymentMiddleware` (`PaymentMiddlewareASGI`) | `app/x402_middleware_pilot.py:372-389` | Registered only when `X402_PAY_TO_ADDRESS` is set (`app/main.py:350`). Gates `GET /pilot/ping` & `GET /base/finality-check` **outside** CORS middleware (see P1-02). |
| 2 | `DiscoveryCorsMiddleware` | `app/discovery_cors.py:62-86` | `ACAO: *` + `OPTIONS 204` + `Access-Control-Expose-Headers: PAYMENT-REQUIRED,PAYMENT-RESPONSE` on `_DISCOVERY_PREFIXES` / `_DISCOVERY_EXACT`. |
| 3 | `CORSMiddleware` | `app/main.py:282-295` | Exact-origin allowlist (`_DEFAULT_CORS_ORIGINS` + env overrides; drops wildcards). |
| 4 | `UpstashAnalyticsMiddleware` | `app/main.py:124-147` | Fires `asyncio.create_task(log_event(...))` on `/api/*` and `/mcp/*` when Upstash REST env vars are set (blocking sync HTTP inside coroutine; see P1-07). |
| 5 | `TrustedProxyHeadersMiddleware` | `app/main.py:181-209` | **Innermost.** Rewrites `scope["client"]`/`scheme` from `X-Forwarded-*` and sets `scope["x402.peer_trusted"]` against `TRUSTED_PROXIES` (or RFC1918 when `RENDER` env set). |

---

## 2. Complete Inventory: FastMCP Tools, Prompts, Resources & FastAPI Routes

### 2.1 FastMCP Tools (`app/mcp_server.py`, 21 Public + 3 Unregistered Operator Helpers)

All 21 public tools are registered on `mcp = CompatibilityFastMCP("x402-micropayments", json_response=True, stateless_http=True)` (`app/mcp_server.py:165-175`), served over Streamable HTTP (`/mcp`, `/mcp/mcp`), legacy SSE (`/mcp-sse/sse`), and stdio (`run_stdio.py`). Every tool routed through `_execute_tool` (`app/mcp_server.py:178-192`) enforces preemptive MCP quota (`quota_store.consume_quota(resolved)`) and returns JSON `ToolResponse {data, meta: ResponseMeta}` (except `x402.policy_check`, `commerce.activate_pro`, `commerce.purchase_credits`, and `city.check`, which have `structured_output=False` and return `CallToolResult` for x402 payment challenges/settlements). Legacy alias `get_agent_card` routes to `x402.agent_card` (`app/mcp_server.py:152-162`).

| # | Tool Name (`app/mcp_server.py` line) | Annotations | Input Schema (`required` in **bold**) | Output Shape | Pricing Tier | Auth / Payment Gate |
|---:|---|---|---|---|---|---|
| 1 | `x402.agent_card` (L195) | `READONLY` | `target_id?: str`, `agent_id?: str` | `ToolResponse` JSON (`card`, `server_card`, `tools_count`) | Free | MCP quota only |
| 2 | `x402.discover` (L273) | `READONLY_EXTERNAL` | `query?: str`, `limit: int=20`, `max_price_usdc?: float`, `agent_id?: str` | `ToolResponse` JSON (CDP Bazaar `/discovery/search`) | Free | MCP quota only |
| 3 | `x402.probe` (L324) | `READONLY_EXTERNAL` | **`url: str`**, `method: str="GET"`, `headers?: dict`, `agent_id?: str` | `ToolResponse` JSON (parsed 402 terms) | Free | MCP quota only (no SSRF guard on MCP tool; see P1-08) |
| 4 | `x402.pay_and_fetch` (L373) | `WRITE_PAYMENT` | **`url: str`**, `method="GET"`, `headers?: dict`, `body?: str`, `preferred_network?: str`, `max_price_usdc?: float`, `agent_id?: str` | `ToolResponse` JSON (`status_code`, `body`, `payment_settled`, `amount_charged_usdc`) | Free (spends host buyer wallet) | MCP quota + requires `EVM_PRIVATE_KEY` or `SVM_PRIVATE_KEY` |
| 5 | `x402.build_seller` (L432) | `WRITE_IDEMPOTENT` | `network="eip155:84532"`, `pay_to?: str`, `price="$0.01"`, `scheme="exact"`, `description`, `resource_url?`, `mime_type="application/json"`, `discoverable?`, `discovery_method="GET"`, `discovery_input_example?`, `discovery_output_example?`, `agent_id?` | `ToolResponse` JSON (`requirements[]`, `payment_required_header`) | Free | MCP quota + `X402_PAY_TO_ADDRESS` (or `pay_to` arg) |
| 6 | `x402.verify` (L520) | `WRITE_PAYMENT` | **`payment_signature: str`**, **`payment_required: str`**, `agent_id?: str` | `ToolResponse` JSON (`is_valid`, `invalid_reason`) | Free | MCP quota only |
| 7 | `x402.policy_check` (L558) | `WRITE_PAYMENT` (`structured_output=False`) | **`payment_required_header: str`**, **`policy: str`** (JSON), `request_digest?: str`, `idempotency_key?: str`, `agent_id?: str` | `CallToolResult` (`isError=True` PaymentRequired OR `ToolResponse` + `_meta["x402/payment-response"]`) | Paid (`POLICY_CHECK_PRICE`, default `$0.01`, `REVENUE_NETWORK`) | Feature flag `POLICY_CHECK_ENABLED` + MCP `_meta["x402/payment"]` verify→claim→quota→settle (`app/mcp_x402_payment.py:528-794`) |
| 8 | `x402.networks` (L609) | `READONLY` | `agent_id?: str` | `ToolResponse` JSON (`SupportedNetworksOutput`) | Free | MCP quota only |
| 9 | `commerce.pro_requirements` (L631) | `READONLY_EXTERNAL` | `agent_id?: str` | `ToolResponse` JSON (Pro challenge + stores authoritative challenge in memory) | Free | MCP quota + `X402_PAY_TO_ADDRESS` |
| 10 | `commerce.activate_pro` (L658) | `WRITE_PAYMENT` (`structured_output=False`) | `payment_signature?: str`, `payment_required?: str`, `agent_id?: str` | `CallToolResult` (`_meta["x402/payment-response"]`) or legacy `ToolResponse` JSON | Paid (`PRO_TIER_PRICE`, default `$29.00`, `REVENUE_NETWORK`) | MCP `_meta["x402/payment"]` (Redis-fenced lock) OR legacy args; authoritative server challenge (`app/commerce_payment.py`) |
| 11 | `commerce.credits_requirements` (L711) | `READONLY_EXTERNAL` | `credits?: int` (default `TOOL_CREDIT_PACK_SIZE=100`), `agent_id?: str` | `ToolResponse` JSON (credits challenge stored per `(agent_id, pack)`) | Free | MCP quota + `X402_PAY_TO_ADDRESS` |
| 12 | `commerce.purchase_credits` (L746) | `WRITE_PAYMENT` (`structured_output=False`) | `payment_signature?: str`, `payment_required?: str`, `credits?: int`, `agent_id?: str` | `CallToolResult` or legacy `ToolResponse` JSON | Paid (`TOOL_CREDIT_PACK_PRICE`, default `$1.00`, `REVENUE_NETWORK`) | MCP `_meta["x402/payment"]` (Redis-fenced lock) OR legacy args; server challenge pack size enforced |
| 13 | `swarm.research` (L805) | `WRITE_PAYMENT` | **`topic: str`**, `max_price_usdc?: float`, `agent_id?: str`, `allow_paid_inputs?: bool` | `ToolResponse` JSON (`SwarmRun`) | Free | Gated by `SWARM_ENABLED=true` (returns error JSON when false) + MCP quota |
| 14 | `swarm.settle` (L856) | `WRITE_PAYMENT` | **`product_id: str`**, **`payment_signature: str`**, **`payment_required: str`**, `agent_id?: str` | `ToolResponse` JSON (composite report + revenue) | Paid (product `price_usdc`, e.g. `$0.05`) | MCP quota + ignores caller `payment_required`, verifies/settles against `swarm_registry` stored challenge |
| 15 | `swarm.revenue` (L893) | `READONLY` | `agent_id?: str` | `ToolResponse` JSON (swarm + storefront revenue report) | Free | MCP quota only |
| 16 | `pulse.base` (L917) | `READONLY_EXTERNAL` | `depth?: int`, `agent_id?: str` | `ToolResponse` JSON (Base EIP-1559 fee & verdict) | Free | MCP quota only |
| 17 | `ops.metrics` (L943) | `READONLY` | `include_processes: bool=False`, `agent_id?: str` | `ToolResponse` JSON (CPU/mem/disk/net health) | Free | MCP quota only |
| 18 | `city.list` (L975) | `READONLY` | `agent_id?: str` | `ToolResponse` JSON (17 public cities + URLs + `$0.01` price) | Free | MCP quota only; emits `agentmail.notify_city_call("catalog")` |
| 19 | `city.sample` (L999) | `READONLY_EXTERNAL` | **`city_code: str`**, `agent_id?: str` | `ToolResponse` JSON (fixed-address sample report) | Free | MCP quota only; emits `agentmail.notify_city_call("sample")` |
| 20 | `city.check` (L1037, wrapped L1437-1449) | `WRITE_PAYMENT` (`structured_output=False`) | **`city_code: str`**, **`address: str`**, `max_price_usdc?: float`, `preferred_network?: str`, `agent_id?: str` | `CallToolResult` (x402 SDK `create_payment_wrapper` PaymentRequired / settlement receipt) | Paid (`CITY_NETWORK_PRICE`, default `$0.01`, `X402_DEFAULT_NETWORK`) | SDK `create_payment_wrapper` (`app/mcp_payments.py:169-182`) via `_meta["x402/payment"]` + MCP quota |
| 21 | `a2a.resolve_card` (L1086) | `READONLY_EXTERNAL` | **`target: str`**, `agent_id?: str` | `ToolResponse` JSON (resolved A2A card + payment extensions) | Free | MCP quota + SSRF guard (`app/a2a_discovery.py`) |

**Unregistered Postmaster-Only Helpers** (`app/mcp_server.py:1114-1226`, NOT decorated with `@mcp.tool` and excluded from public catalog by `OPERATOR_ONLY_MCP_TOOLS` in `app/tools_registry.py:209-211`): `mailrail_send`, `mailrail_status`, `mailrail_inbound` (gated by `refuse_if_not_mailrail_agent(agent_id)`).

**FastMCP Prompts (3):** `x402.buy_paid_api` (`L1230`), `x402.sell_api` (`L1257`), `city.compliance_path` (`L1281`).
**FastMCP Resources (6):** `x402://instructions` (`L1306`), `x402://catalog` (`L1317`), `x402://agent-card` (`L1330`), `x402://server-card` (`L1341`), `x402://tools-manifest` (`L1352`), `x402://pricing-table` (`L1362`).

---

### 2.2 FastAPI Routes Matrix (All 85 Mounted Routes + Built-ins)

#### A. Paid HTTP 402 Endpoints (Storefront Surface — 24+ Live Endpoints)

> **Why independent monitoring (`x402apis`) reports 24 endpoints starting at $0.01/call:**
> `agent_surface.paid_resources()` returns **22** static paid endpoints (`17` public US cities at `/us/{code}/property-check` + `/mn/property-check` + `/base/tx-decision` + `/base/finality-check` + `/agent/property-due-diligence` + `/tasks/us-rental-diligence`), plus **1** pinned Base Network Pulse composite at `/swarm/products/d22bbf5f3c4b4666a6f80980c7bc7c50/purchase` ($0.05, `render.yaml:68`), plus **1** additional mounted paid route (`/demo/paid` or `/x402/policy-check` when `POLICY_CHECK_ENABLED=true`, plus `/pilot/ping` at `$0.001` and 3 unpublished cities `mia`/`atl`/`test` mounted at `/us/{code}/property-check`).

| Method & Path | Source (`file:line`) | Price (Default / Env) | Network Resolution | Payment Pattern | Replay Protection | Side Effects |
|---|---|---|---|---|---|---|
| `GET /us/{city_code}/property-check` (17 public: `mn, sea, nyc, chi, den, sf, lax, bos, phi, orl, nola, moco, gain, kc, atx, bna, sd`; 3 unpublished: `mia, atl, test`) | `app/city_compliance/routes.py:117` | `$0.01` (`CITY_NETWORK_PRICE`) | `X402_DEFAULT_NETWORK` | **Verify → Fetch → Settle** (`deliver_paid_city_report`) | On-chain EIP-3009 nonce only (no server-side cache/lock) | `demand.record_challenge`, `ledger_writer.record_revenue`, `delivery_store`, `agentmail.notify_city_call` (batched), `_mailrail_settlement_receipt` |
| `GET /mn/property-check` | `app/main.py:1780` | `$0.01` (`MN_PROPERTY_CHECK_PRICE`) | `X402_DEFAULT_NETWORK` | **Verify → Fetch → Settle** (`deliver_paid_city_report`) | On-chain EIP-3009 nonce only | Same as above (`product_id="mn-property-check"`) |
| `GET /agent/property-due-diligence` | `app/property_due_diligence_routes.py:22` | `$0.01` (hardcoded `agent.PRICE`) | `X402_DEFAULT_NETWORK` | **Verify → Fetch → Settle** (`deliver_paid_city_report`) | On-chain EIP-3009 nonce only | Same as above (`product_id="property-due-diligence-agent"`) |
| `GET /base/tx-decision` | `app/main.py:1933` | `$0.01` (`TX_DECISION_PRICE`) | `X402_DEFAULT_NETWORK` | **Validate → Verify+Settle → Advise** (`tx_decision.verify_and_settle`) | On-chain EIP-3009 nonce only | `demand`, `ledger_writer`, `delivery_store`, `_mailrail_settlement_receipt` |
| `GET` & `POST /tasks/us-rental-diligence` | `app/diligence_routes.py:118,138` | `$1.50` (`DILIGENCE_PACK_PRICE`, clamped `[$0.75, $2.50]`) | `X402_DEFAULT_NETWORK` | GET=402 crawler helper; POST=**Validate → Verify+Settle → Multi-city fetch** | On-chain EIP-3009 nonce only (`idempotency_key` field accepted in schema at `diligence_pack.py:100` but **never enforced**; see P1-06) | `demand`, `ledger_writer`, `delivery_store`, per-property `agentmail.notify_city_call`, `_mailrail_settlement_receipt` |
| `POST /x402/policy-check` | `app/policy_check_routes.py:86` | `$0.01` (`POLICY_CHECK_PRICE`; gated by `POLICY_CHECK_ENABLED`, default `false`) | `resolve_revenue_network()` | **Validate → Verify → Claim(NX) → Settle → WriteFinal** | Redis/mem `policy_check:delivery:{sha256}` (86400s TTL, fail-closed strict mode) | `demand`, `ledger_writer`, `delivery_store`, `_mailrail_settlement_receipt` |
| `GET` & `POST /swarm/products/{product_id}/purchase` | `app/main.py:1555` | Dynamic (`PULSE_PRICE=$0.05` for pinned Pulse) | `product.network` (`SWARM_SELL_NETWORK`) | **Verify+Settle → Tx-dedup → Deliver** (`swarm_orchestrator.settle_composite_sale`) | `swarm_registry._settled_txs` (in `swarm:registry` JSON snapshot, post-settle only) | `demand`, `swarm_registry.save`, `ledger_writer`, `delivery_store`, `_mailrail_settlement_receipt` |
| `GET /base/finality-check` | `app/x402_middleware_pilot.py:353` | `$0.01` (`FINALITY_CHECK_PRICE`) | Atomic `eip155:*` from `X402_DEFAULT_NETWORK` | **SDK `PaymentMiddlewareASGI`**: Verify → Handler (422 skips settle) → Settle (`on_after_settle`) | On-chain EIP-3009 nonce only | `record_402_challenge`, `_record_settled_revenue`, `record_middleware_delivery` (64KB cap) |
| `GET /pilot/ping` | `app/x402_middleware_pilot.py:345` | `$0.001` (`MIDDLEWARE_PILOT_PRICE`) | Atomic networks from `X402_DEFAULT_NETWORK` | **SDK `PaymentMiddlewareASGI`** | On-chain EIP-3009 nonce only | `record_402_challenge`, `_record_settled_revenue`, `record_middleware_delivery` |
| `GET /demo/paid` | `app/main.py:2060` | `$0.01` (`X402_DEFAULT_PRICE`) | `X402_DEFAULT_NETWORK` | **Verify+Settle → Deliver** (accepts `PAYMENT-SIGNATURE` or `X-PAYMENT`) | On-chain EIP-3009 nonce only | `ledger_writer`, `delivery_store`, `_mailrail_settlement_receipt` (no `demand.record_challenge`) |
| `POST /a2a` (JSON-RPC `message/send`) | `app/main.py:1218` → `app/a2a_rpc.py` | Skill-dependent (`$0.01`–`$1.50` or free `us-cities-catalog`) | Skill-dependent (`X402_DEFAULT_NETWORK` or `resolve_revenue_network()`) | 2-turn `input-required` (`x402.payment.required`) → paid continuation (`x402.payment.payload`); city/pdd skills use `settle_after_fulfillment=True` | `a2a:task:{id}` (7d CAS) + `a2a:fulfill:lock:{id}` (900s NX, **fails open**) + `policy_check:delivery:*` for policy skill | `demand`, `ledger_writer`, `delivery_store`, `x402_latency` |

#### B. Free Discovery, Manifests, Health, Catalog & Public UI Routes

| Method & Path | Source (`file:line`) | Auth / Rate Limit | Purpose |
|---|---|---|---|
| `GET /` | `app/main.py:643` | Public | Static A2A marketplace (`app/static/a2a_marketplace/index.html`) with CSP header |
| `GET /favicon.svg`, `/favicon.ico` | `app/main.py:665` | Public | Inline 402 SVG favicon (`max-age=86400`) |
| `GET /dashboard`, `/dashboard/` | `app/main.py:710` | Public (SPA; operator actions need token) | Built React Mission Control SPA (`app/static/mission_control/index.html`) |
| `GET /dashboard/legacy` | `app/main.py:719` | Public | Legacy single-file operator HTML (`app/dashboard.py`) |
| `GET /health` | `app/main.py:726` | Public | Liveness + revenue facilitator URL, `wallet_configured`, `pay_to_configured` |
| `GET /doctor` | `app/main.py:1098` | Public (10s in-proc cache) | Machine-readable readiness checks (`app/doctor.py`) |
| `GET /ops/status` | `app/main.py:2281` | Public | Compact doctor/config status |
| `GET /upgrade` | `app/main.py:1674` | Public | Tiers, `payment_rails`, x402 Pro & credit flows |
| `GET /.well-known/mcp`, `/.well-known/mcp.json` | `app/main.py:746,751` | Public (`DiscoveryCorsMiddleware`) | MCP manifest (`app/manifest.py`) |
| `GET /.well-known/x402`, `/.well-known/x402.json` | `app/main.py:757,765` | Public (`DiscoveryCorsMiddleware`) | x402scan fan-out manifest (`resources[]` + `resource_details[]`) |
| `GET /.well-known/agent-card.json`, `/.well-known/agent.json`, `GET /a2a` | `app/main.py:773,819,1210` | Public (`DiscoveryCorsMiddleware` on `/.well-known/*`) | A2A Protocol 0.3 Agent Card with skills & x402-a2a extensions |
| `GET /.well-known/agents.json` | `app/main.py:781` | Public (`DiscoveryCorsMiddleware`) | Open agent directory manifest |
| `GET /.well-known/agentic-market.json` | `app/main.py:789` | Public (`DiscoveryCorsMiddleware`) | Agentic.Market discovery manifest |
| `GET /.well-known/funding.json` | `app/main.py:797` | Public (`DiscoveryCorsMiddleware`) | Canonical `payTo`, USDC asset, bounties & GitHub Sponsors metadata |
| `GET /.well-known/mcp/server-card.json` | `app/main.py:805` | Public (`DiscoveryCorsMiddleware`) | Smithery/Glama remote MCP Server Card |
| `GET /server.json` | `app/main.py:813` | Public (`DiscoveryCorsMiddleware`) | Official MCP Registry `server.json` from repo root |
| `GET /.well-known/ai-plugin.json` | `app/main.py:827` | Public (`DiscoveryCorsMiddleware`) | OpenAI/LangChain AI Plugin manifest |
| `GET /.well-known/x402-trust.txt`, `/.well-known/sealkeeper-claim.txt` | `app/main.py:835,844` | Public (`DiscoveryCorsMiddleware`) | Domain ownership verification proofs (plain text) |
| `GET /llms.txt`, `GET /robots.txt` | `app/main.py:850,858` | Public (`DiscoveryCorsMiddleware`) | Agent docs & crawler allowlist |
| `GET /openapi.json`, `/docs`, `/redoc`, `/docs/oauth2-redirect` | FastAPI built-in (`app/main.py:358`) | Public | Discovery-tightened OpenAPI schema (`app/openapi_spec.py`) |
| `GET /cities` | `app/city_compliance/routes.py:23` | Public | `307 Redirect` → `/us/cities` |
| `GET /us/cities` | `app/city_compliance/routes.py:29` | Public (`DiscoveryCorsMiddleware`) | Free catalog of 17 public US cities (triggers `agentmail.notify_city_call("catalog")`) |
| `GET /us/{city_code}/property-check/sample` | `app/city_compliance/routes.py:54` | Public (`DiscoveryCorsMiddleware`) | Free fixed-address sample per city |
| `GET /mn/property-check/sample` | `app/main.py:1710` | Public (`DiscoveryCorsMiddleware`) | Free Minneapolis sample (`1700 Penn Ave N`) |
| `GET /pulse` | `app/main.py:1493` | Public (`DiscoveryCorsMiddleware`) | Live Base Network Pulse preview |
| `GET /demo/paid/info` | `app/main.py:2251` | Public | Free metadata for `/demo/paid` |
| `GET /probe` | `app/main.py:1183` | Public; **10 req/min/IP** (`probe_rate_limiter`) + `validate_probe_url` SSRF guard | Keyless 402 probe proxy |
| `GET /a2a/resolve` | `app/main.py:1251` | Public; **10 req/min/IP** + SSRF guard | External A2A agent card resolver |

#### C. Facilitator Proxy, Telemetry, Ledgers, MailRail & Operator Surfaces

| Method & Path | Source (`file:line`) | Auth / Guard | Notes |
|---|---|---|---|
| `GET /supported`, `/facilitator/supported`, `/facilitator` | `app/main.py:1280,1286` | Public | Standard x402 facilitator discovery |
| `POST /verify`, `/facilitator/verify` | `app/main.py:1308` | **Public (UNAUTHENTICATED, UNLIMITED)** | Proxies verify to CDP/x402 facilitator using server credentials (see P0-02) |
| `POST /settle`, `/facilitator/settle` | `app/main.py:1334` | **Public (UNAUTHENTICATED, UNLIMITED)** | Proxies verify+settle to CDP/x402 facilitator using server CDP Ed25519 key (see P0-02) |
| `POST /seller/requirements` | `app/main.py:1360` | `DASHBOARD_ACTIONS=true` (no `require_operator`!) | Builds seller 402 requirements (`DASHBOARD_ACTIONS=true` in `render.yaml:78`; see P2-04) |
| `GET /stats` | `app/main.py:895` | Hybrid: public summary; operator Bearer reveals `agents[]` + `x402_latency_seconds` | 10s in-proc cache |
| `GET /events` | `app/main.py:1079` | Hybrid: SSE stream; `agent_id` redacted (`agt_<12hex>`) unless operator | No connection cap |
| `GET /quota/{agent_id}` | `app/main.py:1651` | Operator-only (`503` if token unset, `401` if wrong) | Non-consuming quota peek |
| `GET /ledger/{name}` (`spend`\|`revenue`) | `app/main.py:1401` | Public (10s in-proc cache) | Newest 1000 rows; revenue annotated with `is_operator_settle` & `ledger_quality` |
| `GET /ledger-summary/revenue` | `app/main.py:1444` | Public | Raw vs verified external revenue totals |
| `GET /demand`, `/swarm/revenue`, `/swarm/products`, `/swarm/assessment`, `/security`, `/wallet`, `/os`, `/os/history`, `/telemetry` | `app/main.py:1110-1638` | Public | Mission Control read surfaces (`/telemetry` fails on file-backed mode: calls nonexistent `ledger_io.read_ledger_file` at `L1126`, see P1-09) |
| `GET /swarm/runs` | `app/main.py:1458` | Hybrid (`agent_id` redacted for non-operators) | Recent swarm runs (in-memory deque) |
| `POST /pulse/publish` | `app/main.py:1501` | `DASHBOARD_ACTIONS=true` + `require_operator` | Publishes new Pulse listing (`DiscoveryCorsMiddleware` `/pulse` prefix leaks `ACAO:*`, see P1-03) |
| `POST /swarm/run` | `app/main.py:1528` | `SWARM_ENABLED=true` + `DASHBOARD_ACTIONS=true` + `require_operator` | Executes swarm cycle |
| `GET /admin/deliveries`, `/admin/deliveries/{tx_hash}` | `app/delivery_admin.py:14,25` | `require_operator` | Durable settlement delivery records (`ledger:delivery:tx:{tx}`) |
| `GET /mailrail/health`, `/agent/mailrail` | `app/main.py:948,960` | Public | Readiness & postmaster card (no secrets/addresses) |
| `GET /mailrail/ledger`, `/mailrail/inbox`, `/mailrail/stats`, `POST /mailrail/inbound` | `app/main.py:968-1043` | `_mailrail_operator_guard` (`OPERATOR_TOKEN` + allowlisted MailRail agent ID) | Postmaster ledger & inbound ingestion |
| `POST /mailrail/webhooks/agentmail` | `app/main.py:994` | Svix HMAC signature (`MAILRAIL_AGENTMAIL_WEBHOOK_SECRET`, `503` if unset) | AgentMail `message.received` webhook |
| `GET /analytics-dashboard`, `GET /analytics` | `app/main.py:1053,1059` | Public | Upstash Redis REST analytics counters |
| `MOUNT /mcp`, `MOUNT /mcp-sse`, `MOUNT /assets` | `app/main.py:2372,2380,2387` | `/mcp` & `/mcp-sse`: `TransportSecuritySettings` + `_MCP_CORS` + `McpAcceptCompatMiddleware` | MCP Streamable HTTP, Legacy SSE, Vite static assets |

---

## 3. Current HTTP 402 Paid Request Lifecycle

The codebase currently implements **four** distinct payment execution pipelines (plus MCP `_meta` / A2A JSON-RPC):
1. **Deferred-Settle (Verify → Fetch → Settle):** `/us/{city_code}/property-check`, `/mn/property-check`, `/agent/property-due-diligence` (`app/city_compliance/paid_delivery.py:21-104`).
2. **Pre-Settle (Validate → Verify+Settle → Execute):** `/base/tx-decision`, `/tasks/us-rental-diligence`, `/swarm/products/{id}/purchase`, `/demo/paid`.
3. **Claim-Fenced Idempotent (Validate → Verify → Redis NX Claim → Settle → Commit Final):** `POST /x402/policy-check`, MCP `x402.policy_check`, A2A `buyer-payment-policy-check`.
4. **SDK ASGI Middleware (`PaymentMiddlewareASGI`):** `/base/finality-check`, `/pilot/ping` (`app/x402_middleware_pilot.py`).

### 3.1 ASCII Sequence Diagram (Canonical Deferred-Settle City Endpoint + Side Effects)

```text
Buyer Agent                 FastAPI / ASGI Stack              challenge_cache / Redis         CDP Facilitator (Base)       Upstream City API        Ledger / Delivery / MailRail
    |                               |                                   |                             |                           |                             |
    |-- 1. GET /us/mn/property-check ---------------------------------->|                             |                           |                             |
    |      (no PAYMENT-SIGNATURE)   |                                   |                             |                           |                             |
    |                               |-- 2. Check X402_PAY_TO_ADDRESS    |                             |                           |                             |
    |                               |      (503 if unset)               |                             |                           |                             |
    |                               |-- 3. get_or_build(pid, fp) ------>|                             |                           |                             |
    |                               |      key: challenge:{pid}         |                             |                           |                             |
    |                               |   [cache miss -> build_seller_requirements -> GET /supported]-->|                           |                             |
    |                               |   [build fail + stale exists -> serve stale LKG header]         |                           |                             |
    |                               |<-- base64 PAYMENT-REQUIRED -------|                             |                           |                             |
    |                               |-- 4. demand.record_challenge() -->| (HINCRBY demand:402)        |                           |                             |
    |<-- 5. HTTP 402 Payment Required ----------------------------------|                             |                           |                             |
    |       Header: PAYMENT-REQUIRED (x402 v2 accepts[], Bazaar ext)    |                             |                           |                             |
    |       Header: Access-Control-Expose-Headers: PAYMENT-REQUIRED,... |                             |                           |                             |
    |                               |                                   |                             |                           |                             |
    |-- 6. Client signs EIP-3009 TransferWithAuthorization (USDC 6-dec, 300s TTL, random bytes32 nonce)                           |                             |
    |                               |                                   |                             |                           |                             |
    |-- 7. GET /us/mn/property-check?address=1700+Penn+Ave+N ---------->|                             |                           |                             |
    |      Header: PAYMENT-SIGNATURE (base64 PaymentPayload)            |                             |                           |                             |
    |                               |-- 8. Validate address (1-120 ch)  |                             |                           |                             |
    |                               |      (422 before verify/charge)   |                             |                           |                             |
    |                               |-- 9. _decode_payment_inputs()     |                             |                           |                             |
    |                               |      (NO server-side replay lock on HTTP city/tx/diligence!)    |                           |                             |
    |                               |-- 10. POST /verify (Ed25519 CDP JWT) -------------------------->|                           |                             |
    |                               |       Verify EIP-3009 sig, balance, payTo, amount, validBefore  |                           |                             |
    |                               |<-- { isValid: true } -------------------------------------------|                           |                             |
    |                               |   [if invalid -> HTTP 402 + PAYMENT-REQUIRED]                   |                           |                             |
    |                               |                                   |                             |                           |                             |
    |                               |-- 11. mod.check_property(address) --------------------------------------------------------->|                             |
    |                               |<-- normalized city report ------------------------------------------------------------------|                             |
    |                               |   [if upstream raises -> HTTP 503 Retry-After:60, NOT settled!] |                           |                             |
    |                               |                                   |                             |                           |                             |
    |                               |-- 12. settle_payment_after_verify():                            |                           |                             |
    |                               |       a) Re-verify POST /verify ------------------------------->|                           |                             |
    |                               |       b) POST /settle (Ed25519 CDP JWT; submits EIP-3009 tx) -->|                           |                             |
    |                               |          [USDC contract checks authorizationState[from][nonce]] |                           |                             |
    |                               |<-- { success: true, transaction: 0x..., payer: 0x... } ---------|                           |                             |
    |                               |                                   |                             |                           |                             |
    |                               |-- 13. _mailrail_settlement_receipt() ------------------------------------------------------------------------------------>|
    |                               |       [BUG P1-01: passes amount_usdc= to amount= -> TypeError swallowed!]                                                 |
    |                               |-- 14. ledger_writer.record_revenue() ------------------------------------------------------------------------------------>|
    |                               |       a) delivery_store.try_record_delivery (ledger:delivery:tx:{tx}, 64KB cap)                                           |
    |                               |       b) RPUSH ledger:revenue + LTRIM -50000 -1 + invalidate 10s /ledger cache                                            |
    |                               |-- 15. agentmail.notify_city_call("paid_settle") ------------------------------------------------------------------------->|
    |                               |       [SYNC httpx.post to AgentMail API when batch==2; blocks event loop!]                                                |
    |                               |-- 16. JSON structured log (app/logging_config.py -> stdout)                                                               |
    |<-- 17. HTTP 200 OK -----------------------------------------------|                             |                           |                             |
    |        Header: PAYMENT-RESPONSE (base64 Settlement JSON)          |                             |                           |                             |
    |        Body: normalized city compliance JSON report               |                             |                           |                             |
```

> **Note on Claim-Fenced Paths (`POST /x402/policy-check` & MCP Commerce):** Between step 10 (`verify`) and step 12 (`settle`), `policy_check` performs `SET policy_check:delivery:{sha256} NX EX 86400` (`app/policy_check.py:884-903`), and MCP commerce (`commerce.activate_pro` / `commerce.purchase_credits`) acquires a fenced Redis lock `SET mcp_settle:lock:{payload_hash}:{challenge_fp} <token> NX EX 120`, checks `mcp_settle:result:...`, writes `mcp_settle:attempt:...`, settles, caches the result (`EX 86400`), and releases via Lua compare-and-delete (`app/mcp_settlement_store.py:39-46`).

---

## 4. Security & Financial Invariants Audit

### 4.1 Canonical `payTo` Wallet Resolution & Env-Var Precedence

- **Canonical live cashier:** `0x0d25A44f74868eCE53B305C97139CF4B62963410` (pinned in `render.yaml:19-20`).
- **Env var:** `X402_PAY_TO_ADDRESS` (`app/config.py:85`, whitespace-stripped via `_strip_pay_to_address` validator at `app/config.py:103-110`).
- **Hardcoded defaults / silent fallbacks found:**
  1. `app/agent_surface.py:27,82`: `DEFAULT_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410"`; `_pay_to()` silently returns `settings.x402_pay_to_address or DEFAULT_PAY_TO` for `/.well-known/x402`, `/.well-known/funding.json`, `/.well-known/agent-card.json`, and `/llms.txt`. When `X402_PAY_TO_ADDRESS` is unset, HTTP 402 routes return `503 seller_not_configured` while discovery manifests still advertise `DEFAULT_PAY_TO`.
  2. `app/mcp_payments.py:9,83`: `pay_to = settings.x402_pay_to_address or DEFAULT_PAY_TO` — **silent fallback on live MCP `city.check` payment challenge generation!** If `X402_PAY_TO_ADDRESS` is unset in a forked/staging deployment, `city.check` silently routes funds to the hardcoded `DEFAULT_PAY_TO` instead of failing closed.
  3. `app/static/a2a_marketplace/index.html:150,205`, `server.json:29`, `.github/workflows/ci.yml:27`, `.github/workflows/sale-watch.yml:30`: Hardcoded `0x0d25A44f74868eCE53B305C97139CF4B62963410` strings (drift risk on cashier rotation).
  4. **Missing canonical `payTo` check before settlement on `master`:** `app/x402_services.py:976-1071` (`settle_payment_after_verify` and `_verify_and_settle_payment`) do NOT validate that `requirements.pay_to == settings.x402_pay_to_address` before settling (e.g., if a stale cached challenge or caller-supplied requirement names a retired cashier). *(Open PR #951 commit `37c66b9` adds `_noncanonical_pay_to_in_header` / `_reject_noncanonical_pay_to`, though it only inspects `accepts[0]` in the pre-decode check and does not guard `facilitator_settle`.)*

### 4.2 USDC Decimal Precision & Atomic Unit Conversions (6 Decimals)

**Zero usage of `decimal.Decimal` exists anywhere in `app/`.** Every USD-to-atomic and atomic-to-USD conversion uses binary IEEE-754 `float`:

| Location | Formula | Risk / Observation |
|---|---|---|
| `app/x402_services.py:521-530` (`usdc_cap_atomic`) | `int(round(float(max_price_usdc) * 1_000_000))` | Uses `round()` to avoid `9999` truncation, but still `float`-based. |
| `app/x402_services.py:357` (`discover_services`) | `max_atomic = int(params.max_price_usdc * 1_000_000)` | **Truncating `int()`!** `int(0.01 * 1_000_000)` or `int(0.29 * 1_000_000)` (`289999`) silently drops exact-price Bazaar listings! |
| `app/x402_services.py:553-572` (`atomic_to_units`) | `atomic / (10 ** asset_decimals(network, asset))` | Returns `float`; falls back to `DEFAULT_ASSET_DECIMALS = 6`. |
| `app/x402_services.py:817-832` (offline fallback in `build_seller_requirements`) | `atomic = float(price_str) * 1_000_000`; `str(int(round(atomic)))`; defaults asset to Base **mainnet** USDC `0x833589...` even for `eip155:84532` (Base Sepolia!) with `extra={}` | Offline fallback produces an **invalid Base Sepolia USDC address** and omits EIP-712 domain `extra` (`name`, `version`) required by EIP-3009 clients. |
| `app/commerce_payment.py:42-47` (`_price_to_atomic`) | `int(round(float(raw) * 1_000_000))`; returns `0` on `ValueError` | Returning `0` on unparseable config weakens `min_amount_atomic` check to `>= 0` (fail-open on config typo!). |
| `app/mcp_x402_payment.py:145-153` (`_min_atomic_for_challenge`) | `int(round(float(raw) * 1_000_000))` | Duplicates price-to-atomic logic in a 4th place. |
| `app/agent_surface.py:1204-1210` (`_price_to_atomic_usdc`) | `int(round(float(raw) * 1_000_000))` | Duplicates price-to-atomic logic in a 5th place. |
| `app/swarm/ledger_writer.py:22-24` & `app/delivery_store.py:161` | `int(round(amount_usdc * 1_000_000))` | Round-trips `str -> float -> int` on every revenue row. |
| `app/x402_services.py:958-965, 1235-1242` (`_mailrail_settlement_receipt`) | `amt = float(settlement.get("amount") or 0.0)` + calls `format_settlement_receipt(..., amount_usdc=amt)` | **Two bugs:** (1) kwarg `amount_usdc` does not exist on `mailrail.format_settlement_receipt(payer, amount, ...)` (`app/mailrail.py:313`), raising `TypeError` every time; (2) `settlement.get("amount")` is atomic units (`"10000"`), which would render as `$10000.0000 USDC` if the kwarg bug were fixed! |

### 4.3 Replay-Protection Guarantees & Redis Failure Behavior

| Store / Surface | Exact Redis Key Format | TTL | Concurrency / Race Handling | Failure Behavior When Redis Unavailable |
|---|---|---|---|---|
| **MCP Commerce Settlement** (`app/mcp_settlement_store.py`) | `mcp_settle:result:{sha256(payload)}:{sha256(header)}` <br> `mcp_settle:attempt:{...}` <br> `mcp_settle:lock:{...}` | Result: `86400s` (24h)<br>Attempt: `86400s`<br>Lock: `120s` | `SET NX EX 120` with random token + Lua compare-and-delete unlock (`L39-46`); waiters poll 120×50ms (6s); `ambiguous_settlement` state blocks re-settle | `REDIS_URL` set & `MCP_COMMERCE_REDIS_STRICT=true`: **fail closed** (`402 redis_unavailable_mcp_commerce`). `REDIS_URL` unset: in-proc `_settlement_cache` dict (no TTL, unbounded). Note: opens a **dedicated Redis connection** separate from `app/redis_client.py`! |
| **Policy Check Delivery** (`app/policy_check.py:807-970`) | `policy_check:delivery:{sha256(payer_fp + "\n" + ("idem:"\|"proof:") + key)}` | `86400s` (24h) | `GET` → `SET NX EX 86400` (`claimed` → `final`); waiters poll 120×50ms (6s); conflict returns `409` | `REDIS_URL` set & `POLICY_CHECK_IDEMPOTENCY_REDIS_STRICT=true`: **fail closed** (`503`). `REDIS_URL` unset: in-proc `_DELIVERY_MEM` dict (no TTL, unbounded). |
| **A2A Task Store & Fulfillment Lock** (`app/a2a_task_store.py`, `app/a2a_fulfillment_lock.py`) | `a2a:task:{task_id}` <br> `a2a:fulfill:lock:{task_id}` | Task: `604800s` (7d)<br>Lock: `900s` (15m) | Task: `WATCH/MULTI` CAS on `_a2a_rev` (32 retries). Lock: `SET NX EX 900` (non-fenced `DEL` on release). | Task: `A2A_TASK_STORE_REDIS_STRICT=true` fails closed (`JSONRPC -32603`). **Lock: fails OPEN (`try_acquire` returns `True` on Redis error or `None` at `app/a2a_fulfillment_lock.py:21-29`)!** |
| **Swarm Composite Settlement** (`app/swarm/registry.py:124-132`) | `swarm:registry` (single JSON blob containing `settled_txs[]`) | None (persistent) | In-memory `set` check **after** on-chain settle; non-atomic whole-blob `SET` overwrites concurrent workers. `tx=None` always accepted. | Falls back to `ledger/products.json` (ephemeral on Render). |
| **Quota & Legacy Stripe** (`app/commerce.py:381-435`) | `agent:{id}:tier`, `agent:{id}:credits`, `agent:{id}:month:{YYYY-MM}`, `stripe:fulfilled:{key}` | Month: `40d` (`3456000s`); others: none | `DECRBY` credits (clamped ≥0, slight race on concurrent credit spend); `SETNX` on Stripe key. Opens a **third separate Redis connection** (`L493`). | Falls back to `InMemoryQuotaStore` (loud error log + `/doctor` FAIL). |
| **HTTP Per-Request Endpoints** (`/us/{code}/property-check`, `/mn/property-check`, `/base/tx-decision`, `/tasks/us-rental-diligence`, `/agent/property-due-diligence`, `/base/finality-check`, `/demo/paid`) | **None** | N/A | **No server-side nonce/signature cache or in-flight lock.** Relies exclusively on EIP-3009 `authorizationState[authorizer][nonce]` on-chain uniqueness at settle time. | N/A — concurrent identical requests can both pass `verify_payment`, double-hit upstream city APIs, and race on `settle_payment`. |

### 4.4 CORS Policy, Trusted-Proxy Handling & Rate-Limiting Boundaries

- **CORS (`app/main.py:215-295`, `app/discovery_cors.py`):**
  - Default exact origins (12 origins): `x402-mission-control.vercel.app`, `kwizzle-landing-page.onrender.com`, `kwizzlesurp.com`, `www.kwizzlesurp.com`, `localhost`/`127.0.0.1` ports `5173`/`5174`, `smithery.ai`, `www.smithery.ai`, `server.smithery.ai`, `x402-mcp--kwizzlesurp10.run.tools`. Wildcards are stripped from `CORS_ALLOWED_ORIGINS` / `CORS_EXTRA_ORIGINS` (`MCP_CORS_ORIGINS="*"` is explicitly allowed if set).
  - `DiscoveryCorsMiddleware` sets `ACAO: *` on `_DISCOVERY_PREFIXES` and `_DISCOVERY_EXACT`. **Two verified defects:** (1) `_InstrumentedPaymentMiddleware` wraps *outside* `DiscoveryCorsMiddleware`, so `GET /base/finality-check` 402s have `ACAO: None` and `Expose-Headers: None`; (2) `"/pulse"` in `_DISCOVERY_PREFIXES` (`app/discovery_cors.py:29`) matches `/pulse/publish`, returning `OPTIONS 204` + `ACAO: *` on an operator mutation endpoint.
- **Trusted Proxies (`app/main.py:160-209, 305-330`, `Dockerfile:34`):**
  - `uvicorn` runs with `--no-proxy-headers`; `TrustedProxyHeadersMiddleware` reads `TRUSTED_PROXIES` (rejects `"*"`) or defaults to RFC1918 (`10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`) when `RENDER` env var is present.
  - `_public_base_from_request()` honours `X-Forwarded-Host` / `X-Forwarded-Proto` **only** when `TRUST_FORWARDED_HOST=true` AND `scope["x402.peer_trusted"] == True` AND host is not loopback.
  - A2A rate-limit IP extraction (`app/a2a_rpc.py:123-147`) likewise checks `scope["x402.peer_trusted"]` before trusting `CF-Connecting-IP`/`X-Real-IP`/`X-Forwarded-For`.
- **Rate-Limiting Boundaries:**
  - `GET /probe` & `GET /a2a/resolve`: `ProbeRateLimiter` — 10 req / 60s per `request.client.host`, in-memory only (`app/probe_rate_limit.py:17-39`).
  - `POST /a2a` (new paid tasks): `_A2A_CREATE_LIMIT = 30` / 60s per IP, in-memory only (`app/a2a_rpc.py:57-59`).
  - MCP tools: Free tier `500/month`, `10/min` (in-memory sliding window per `agent_id`); Pro tier `50,000/month`, `120/min` (`app/commerce.py:179-245`). Note: `agent_id` is self-asserted; callers omitting `agent_id` get a fresh UUID per call (`resolve_agent_id`, `L64-69`), trivially bypassing free-tier limits!
  - **Unthrottled routes:** `/verify`, `/settle`, `/facilitator/*`, `/us/{code}/property-check/sample`, `/mn/property-check/sample`, `/pulse`, `/doctor`, `/stats`, `/telemetry`, `/events` (SSE), `/us/cities` (and note each `/us/cities` or `/sample` hit triggers MailRail outbox writes/AgentMail calls!).

---

## 5. CI Workflows & Baseline Test / Lint / Type-Check Audit

### 5.1 GitHub Actions Workflows (`.github/workflows/`, 8 Workflows)

| Workflow File | Trigger | Runner | Permissions | Purpose & Notable Gaps |
|---|---|---|---|---|
| `ci.yml` | `push`, `pull_request` | `[self-hosted, linux, x64]` | default | Runs `pytest -v` (with `X402_PAY_TO_ADDRESS` pinned), `dashboard` `vitest`, `desktop-admin` `vitest` + `build`. **Gaps:** No `ruff`, no `mypy`, no `dashboard` `tsc --noEmit`, no live Redis service container. |
| `add-only.yml` | `pull_request`, `push` (`master`) | `[self-hosted, linux, x64]` | `contents:read`, `issues:write`, `pull-requests:read` | **5 jobs:** `classify` (`scripts/add_only_guard.py`) → `add-only-ok` (new files only) OR (`notify` opens `change-control` issue assigned to `kwizzlesurp10-ctrl` + `operator-approve` GitHub Environment gate) → `change-control` (required check + auto-closes issue on green). **Critical for Prompts 1.2 & 1.3:** Modifying existing files requires operator approval click; additive new modules pass `add-only-ok` automatically. |
| `change-control-sweep.yml` | `cron: "17 4 * * *"`, `workflow_dispatch` | `[self-hosted, linux, x64]` | `contents:read`, `issues:write` | Backstop script `scripts/close_change_control_issues.py` closing already-resolved `change-control` issues. |
| `mcp-registry-publish.yml` | `push` tag `v*`, `workflow_dispatch` | `[self-hosted, linux, x64]` | `id-token:write`, `contents:read` | Publishes `server.json` to official MCP Registry via GitHub OIDC (`mcp-publisher`). |
| `sale-watch.yml` | `cron: "*/30 * * * *"`, `workflow_dispatch` | `[self-hosted, linux, x64]` | `contents:read`, `issues:write` | Runs `scripts/sale_watch_run.py`: scans Base USDC transfers + `/ledger/revenue` for external payers, opens GitHub issue alerts. |
| `storefront-monitor.yml` | `cron: "*/15 * * * *"`, `workflow_dispatch` | `ubuntu-latest` | `contents:read` | Checks `/health`, `/doctor`, and 402+`PAYMENT-REQUIRED` on **only 3 endpoints** (`pulse-listing`, `tx-decision`, `mn-property`) — does not monitor `/us/{code}/property-check`, `/base/finality-check`, `/tasks/us-rental-diligence`, `/agent/property-due-diligence`, or `/mcp`. |
| `task-watch.yml` | `cron: "*/30 * * * *"`, `workflow_dispatch` | `[self-hosted, linux, x64]` | `contents:read`, `issues:write` | Polls `@0xwork/cli discover` for `Writing,Research,Code,Data` bounties; opens alert issues (read-only). |
| `thread-watch.yml` | `cron: "*/30 * * * *"`, `workflow_dispatch` | `[self-hosted, linux, x64]` | `contents:read`, `issues:write` | Polls outreach PRs (`BankrBot/skills#588`, `Merit-Systems/agentcash-skills#27`, `Haustorium12/gold-402#75`) for maintainer replies. |

### 5.2 Mocked Payment Paths & Test Coverage Gaps

- **Hermetic mock (`tests/conftest.py:1-155`):** Starts an in-process `ThreadingHTTPServer` mocking `GET /facilitator/supported` and `GET /discovery/resources` (disabled when `X402_LIVE_TESTS=1`).
- **Mocked-out payment verification/settlement:** `POST /verify` and `POST /settle` are NOT implemented in `_MockX402Backend`; unit tests monkeypatch `verify_payment`, `settle_payment`, `_verify_and_settle_payment`, or `x402ResourceServer` directly. No end-to-end local Anvil/EIP-3009 signature + contract execution test exists in CI.
- **Skipped tests (28 total in baseline run):** Real multi-process Redis tests (`tests/redis_mp_helpers.py:35`, `tests/test_a2a_redis_cas_concurrent.py:48`), live Base RPC (`tests/test_sale_watch_base.py:424`), external evidence files (`test_drive_evidence.py`, `test_docker_evidence.py`), and conditional feature-flag tests (`policy-check` disabled by default).
- **Import-time network leak:** Importing `app.mcp_server` triggers `city_check_payment_wrapper()` (`app/mcp_server.py:1443`) → `x402ResourceServer.initialize()` → synchronous `GET https://api.cdp.coinbase.com/platform/v2/x402/supported` when CDP creds exist in `.env`, inflating cold-start latency and violating hermetic test isolation.

### 5.3 Verbatim Baseline Test, Lint & Type-Check Outputs

#### 1) `pytest` — Unfiltered CI Command (Exit Code `2` — local `.venv` missing `svix`)
```text
$ time X402_PAY_TO_ADDRESS='0x0d25A44f74868eCE53B305C97139CF4B62963410' .venv/bin/python -m pytest -q --tb=short

==================================== ERRORS ====================================
______________ ERROR collecting tests/test_mailrail_agentmail.py _______________
ImportError while importing test module '/home/keef/x402-mcp/tests/test_mailrail_agentmail.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
../anaconda3/lib/python3.13/importlib/__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/test_mailrail_agentmail.py:12: in <module>
    from svix.webhooks import Webhook
E   ModuleNotFoundError: No module named 'svix'
=============================== warnings summary ===============================
.venv/lib/python3.13/site-packages/websockets/legacy/__init__.py:6
  /home/keef/x402-mcp/.venv/lib/python3.13/site-packages/websockets/legacy/__init__.py:6: DeprecationWarning: websockets.legacy is deprecated; see https://websockets.readthedocs.io/en/stable/howto/upgrade.html for upgrade instructions
    warnings.warn(  # deprecated in 14.0 - 2024-11-09

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
ERROR tests/test_mailrail_agentmail.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 warning, 1 error in 1.57s

real	0m2.161s
user	0m1.739s
sys	0m0.151s
```

#### 2) `pytest` — Full Suite Excluding Missing-`svix` Module (Exit Code `0`, `1252 passed, 28 skipped`, `145.29s`)
```text
$ time X402_PAY_TO_ADDRESS='0x0d25A44f74868eCE53B305C97139CF4B62963410' .venv/bin/python -m pytest -q --ignore=tests/test_mailrail_agentmail.py --tb=short
.............................s.......................................... [  5%]
........................................................................ [ 11%]
........................................................................ [ 16%]
........................................................................ [ 22%]
........................................................................ [ 28%]
........................................................................ [ 33%]
........................................................................ [ 39%]
...................ssss..........ssssssssssssssss....................... [ 45%]
........................................................................ [ 50%]
........................................................................ [ 56%]
........................................................................ [ 61%]
..............................................s......................... [ 67%]
.....................................................................s.. [ 73%]
......................................................ssss.............. [ 78%]
...................................................s.................... [ 84%]
........................................................................ [ 90%]
........................................................................ [ 95%]
........................................................                 [100%]
=============================== warnings summary ===============================
.venv/lib/python3.13/site-packages/websockets/legacy/__init__.py:6
  /home/keef/x402-mcp/.venv/lib/python3.13/site-packages/websockets/legacy/__init__.py:6: DeprecationWarning: websockets.legacy is deprecated; see https://websockets.readthedocs.io/en/stable/howto/upgrade.html for upgrade instructions
    warnings.warn(  # deprecated in 14.0 - 2024-11-09

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
1252 passed, 28 skipped, 1 warning in 145.29s (0:02:25)

real	2m25.938s
user	0m21.304s
sys	0m1.141s
PYTEST_EXIT=0
```

#### 3) `ruff` Lint Baseline (Exit Code `1` — 86 total findings)
```text
$ ruff check app/ tests/ --statistics
57	F401	[*] unused-import
 9	E402	[ ] module-import-not-at-top-of-file
 9	F811	[ ] redefined-while-unused
 6	F841	[*] unused-variable
 3	F541	[*] f-string-missing-placeholders
 1	E741	[ ] ambiguous-variable-name
 1	F821	[ ] undefined-name
EXIT=1
```
*(Notable: `F821` undefined `pytest` type annotation at `tests/test_agent_surface.py:295`; duplicate test definitions `test_well_known_mcp_json_alias` & `test_get_a2a_returns_agent_card` in `tests/test_manifest.py:91,98` shadowing lines `22,30`.)*

#### 4) `mypy` Type-Check Baseline (Exit Code `1` — 254 errors in 22 files)
```text
$ mypy app/ --ignore-missing-imports
...
app/main.py:1126: error: Module "app.ledger_io" has no attribute "read_ledger_file"  [attr-defined]
app/adapters/olas_mech_adapter.py:138: error: Module has no attribute "get_tx_decision"  [attr-defined]
app/adapters/olas_mech_adapter.py:145: error: Module has no attribute "get_finality_check"  [attr-defined]
app/adapters/nevermined_adapter.py:112: error: Value of type "dict[str, object] | None" is not indexable  [index]
app/adapters/nevermined_adapter.py:114: error: Argument "required_credits" to "verify_payment_header" of "NeverminedAdapter" has incompatible type "object | Any"; expected "int"  [arg-type]
app/adapters/nevermined_adapter.py:157: error: Module has no attribute "get_tx_decision"  [attr-defined]
Found 254 errors in 22 files (checked 114 source files)
EXIT=1
```

#### 5) Frontend `dashboard/` (`vitest` + `tsc`) & `desktop-admin/` (`vitest`) (All Exit Code `0`)
```text
$ (cd dashboard && time pnpm vitest run && pnpm exec tsc --noEmit)
 Test Files  26 passed (26)
      Tests  108 passed (108)
   Start at  17:02:25
   Duration  2.56s (transform 2.08s, setup 0ms, import 4.28s, tests 3.09s, environment 12.44s)
real	0m3.144s
VITEST_EXIT=0
TSC_EXIT=0

$ (cd desktop-admin && time pnpm vitest run)
 Test Files  4 passed (4)
      Tests  7 passed (7)
   Start at  17:02:49
   Duration  970ms (transform 208ms, setup 380ms, import 346ms, tests 262ms, environment 1.81s)
real	0m1.454s
DESKTOP_VITEST_EXIT=0
```

---

## 6. Invariant & Risk Register (Ranked P0–P2)

### P0 — Critical Security & Financial Invariants

| ID | Risk / Invariant Violation | Exact Location(s) | Impact & Required Pre-Flight / Remediation |
|---|---|---|---|
| **P0-01** | **No canonical `payTo` verification before settlement on `master`** | `app/x402_services.py:976-1071` (`settle_payment_after_verify`, `_verify_and_settle_payment`) | A stale cached challenge or caller-supplied `payment_required` naming a retired/attacker `pay_to` can pass verify+settle. *(PR #951 `37c66b9` partially mitigates by checking `accepts[0]`; must validate ALL `accepts[]` AND the matched requirement across all rails.)* |
| **P0-02** | **Unauthenticated, unthrottled facilitator proxy routes** | `app/main.py:1308-1357`, `app/x402_services.py:1126-1267` (`POST /verify`, `/settle`, `/facilitator/verify`, `/facilitator/settle`) | Any anonymous caller can invoke `POST /settle` using the server's CDP Ed25519 API key to verify/settle arbitrary third-party payloads, exhausting CDP rate limits/quotas and triggering MailRail receipts. Gate behind operator auth, canonical `payTo` allowlist, or strict per-IP rate limiting. |
| **P0-03** | **Silent hardcoded `DEFAULT_PAY_TO` fallback on live MCP paid tool** | `app/mcp_payments.py:9,83`; `app/agent_surface.py:27,82` | If `X402_PAY_TO_ADDRESS` is unset, `city.check` silently mints challenges paying the hardcoded `0x0d25A44f...` instead of failing closed (`503`), and discovery manifests advertise `DEFAULT_PAY_TO` while HTTP routes `503`. |
| **P0-04** | **No server-side replay/in-flight single-flight guard on per-request HTTP 402 routes** | `app/city_compliance/paid_delivery.py:37-76`, `app/main.py:1994-2009`, `app/diligence_routes.py:189-203` | Concurrent requests carrying the same `PAYMENT-SIGNATURE` can both pass `verify_payment`, double-execute upstream city APIs, and race on `settle_payment`. Must be unified inside `PaymentRail` with atomic Redis single-flight lock before Session Channels are introduced. |
| **P0-05** | **A2A fulfillment lock fails OPEN when Redis is unreachable** | `app/a2a_fulfillment_lock.py:21-29` | `try_acquire()` returns `True` when Redis is `None` or raises, allowing duplicate concurrent paid-skill executions during transient Redis blips even when `A2A_TASK_STORE_REDIS_STRICT=true`. |

### P1 — High Operational, Correctness & Protocol Risks

| ID | Risk / Invariant Violation | Exact Location(s) | Impact & Remediation |
|---|---|---|---|
| **P1-01** | **MailRail auto-receipt dispatch always throws `TypeError` + atomic unit mismatch** | `app/x402_services.py:958-965, 1235-1242` vs `app/mailrail.py:313-320` | Passes `amount_usdc=float(settlement.get("amount"))` to `format_settlement_receipt(payer, amount, ...)`; fails silently on every settlement AND would misformat atomic `"10000"` as `$10000.0000 USDC`. Fix by calling `mailrail.dispatch_settlement_receipt(...)`. |
| **P1-02** | **Middleware order strips CORS headers from `/base/finality-check` 402 responses** | `app/main.py:282-301, 350`; `app/x402_middleware_pilot.py:570-573` | Empirically verified: `GET /base/finality-check` returns `402` with `ACAO: None` and `Expose-Headers: None` because `_InstrumentedPaymentMiddleware` (index 1) wraps outside `DiscoveryCorsMiddleware` (index 2). |
| **P1-03** | **`DiscoveryCorsMiddleware` `/pulse` prefix leaks `ACAO: *` to `/pulse/publish`** | `app/discovery_cors.py:29` | Empirically verified: `OPTIONS /pulse/publish` returns `204` with `ACAO: *`. Remove `"/pulse"` from `_DISCOVERY_PREFIXES` (keep in `_DISCOVERY_EXACT` only). |
| **P1-04** | **Binary `float` money math & truncating `int()` in Bazaar filter + broken offline fallback** | `app/x402_services.py:357, 817-842`; `app/commerce_payment.py:42-47`; `app/swarm/ledger_writer.py:24` | Replace all `float` USDC math with `decimal.Decimal` quantized to `1e-6` atomic `int`. Fix `build_seller_requirements` offline fallback (uses mainnet USDC `0x833589...` on Sepolia and omits EIP-712 `extra`). |
| **P1-05** | **Synchronous network I/O blocks FastAPI event loop & import-time cold starts** | `app/mcp_server.py:1443` (import-time CDP `/supported`); `app/mailrail.py:93,125,147` (sync `httpx.post` inside async routes); `app/main.py:136-145` (sync `upstash_redis.Redis` inside `create_task`) | Offload MailRail & Upstash calls to async `httpx` / background worker; make `city_check_payment_wrapper()` lazy on first call or lifespan init (not import time). |
| **P1-06** | **Unimplemented `idempotency_key` on `/tasks/us-rental-diligence` & leaked claim on MCP quota error** | `app/diligence_pack.py:100` (field ignored in `app/diligence_routes.py:138-269`); `app/mcp_x402_payment.py:694-715` | Diligence pack accepts `idempotency_key` but never deduplicates ($1.50 double-charge risk on retry). In MCP `x402.policy_check`, `QuotaExceededError` after `delivery_try_claim_or_hit_async` never calls `delivery_abort_claim_sync`, stranding the claim key for 24h. |
| **P1-07** | **Three separate Redis client pools + silent non-atomic `swarm:registry` overwrite** | `app/redis_client.py:28`, `app/commerce.py:493`, `app/mcp_settlement_store.py:55`, `app/swarm/registry.py:48-51` | Opens 3 independent Redis connections per worker (free-tier connection pressure). `swarm:registry` does whole-blob `GET/SET` without `WATCH/MULTI`. |
| **P1-08** | **SSRF gap on MCP `x402.probe` / `x402.pay_and_fetch` & self-asserted `agent_id` quota bypass** | `app/mcp_server.py:324-429`, `app/commerce.py:64-69` | HTTP `/probe` calls `validate_probe_url`, but MCP `x402.probe` calls `x402_services.get_payment_requirements` directly without SSRF check. Omitting `agent_id` mints a fresh UUID per call, bypassing `free_tier_monthly_quota`. |
| **P1-09** | **Runtime `AttributeError` in `GET /telemetry` & broken cross-protocol adapters** | `app/main.py:1126` (`ledger_io.read_ledger_file` does not exist); `app/adapters/olas_mech_adapter.py:138,145`; `app/adapters/nevermined_adapter.py:157` | `GET /telemetry` crashes with 500 whenever `ledger_store is None` (local/fallback mode). |

### P2 — Medium Architecture Hygiene, Distribution & Observability Risks

| ID | Risk / Gap | Exact Location(s) | Impact & Remediation |
|---|---|---|---|
| **P2-01** | **Stale Render URL in `vercel.json` & wrong SSE path in `server.json`** | `vercel.json:8` (`x402-mission-control.onrender.com` instead of `x402-mcp.onrender.com`); `server.json:19` (`/sse` instead of `/mcp-sse/sse`) | Vercel proxy rewrites and MCP Registry SSE clients hit dead URLs. |
| **P2-02** | **Unbounded in-memory dicts/sets** | `app/mailrail.py:25` (`_SEEN_KEYS`), `app/commerce_payment.py:37-39`, `app/mcp_x402_payment.py:42`, `app/policy_check.py:810`, `app/probe_rate_limit.py:22`, `app/a2a_rpc.py:59` | Slow memory growth on long-lived Render instances; add bounded LRU/TTL eviction. |
| **P2-03** | **Dead legacy Stripe rail advertised in `/upgrade` & `/.well-known/mcp`** | `app/payment_rails.py:17-22`, `app/main.py:1674` | Advertises `stripe.primary: True` and nonexistent `/stripe/checkout`, `/stripe/webhook` routes (`stripe_secret_key` does not exist in `Settings`). |
| **P2-04** | **`POST /seller/requirements` lacks `require_operator` while `DASHBOARD_ACTIONS=true` in prod** | `app/main.py:1360-1377`, `render.yaml:78` | Publicly callable in production; triggers synchronous facilitator `initialize()` per call (DoS vector). |
| **P2-05** | **Partial storefront monitoring & missing lint/type gates in CI** | `.github/workflows/storefront-monitor.yml:68-70`, `.github/workflows/ci.yml` | Only 3 of 24+ paid endpoints monitored; `ruff`/`mypy`/`tsc` not enforced in CI; local `.venv` missing `svix`. |
| **P2-06** | **Fallback `accepts[0]` selection on mismatch in `_decode_payment_inputs`** | `app/x402_services.py:257-271` | If buyer's `payload.accepted` `(network, asset)` matches none of `accepts[]`, silently falls back to `accepts[0]` instead of rejecting explicitly. |

---

## 7. Seam Design for Prompts 1.2 (`PaymentRail`) & 1.3 (`TelemetryHooks`)

> **Add-Only Governance Alignment (`.github/workflows/add-only.yml`):** New modules (`app/rails/...`, `app/telemetry/...`, `tests/test_rails_*.py`, `tests/test_telemetry_*.py`) pass `add-only-ok` automatically; wiring them into existing files (`app/main.py`, `app/city_compliance/paid_delivery.py`, `app/mcp_server.py`, `app/x402_services.py`, `dashboard/src/types/api.ts`) should be consolidated into minimal, clean seam commits for a single `operator-approve` review.

### 7.1 `PaymentRail` Abstraction Seam (Prompt 1.2: Dual-Rail EIP-3009 + Session Channels)

**Design Goals:**
1. **Zero breaking changes** to existing HTTP 402 (`PAYMENT-REQUIRED` / `PAYMENT-SIGNATURE` / `PAYMENT-RESPONSE`), MCP (`_meta["x402/payment"]` / `_meta["x402/payment-response"]`), or A2A (`x402.payment.*`) clients.
2. **Exact integer atomic accounting (`int`, 6 decimals for USDC)** everywhere inside the rail interface — no `float` anywhere on the money path.
3. **Backward-compatible wire negotiation:**
   - Unpaid 402 responses keep `PAYMENT-REQUIRED` verbatim and MAY add a non-breaking `extensions.session_channel` block (plus `Access-Control-Expose-Headers` including `X-X402-Session-Receipt`).
   - Incoming paid requests are dispatched by `PaymentRailRouter`:
     - If `X-X402-Session` (HTTP) or `_meta["x402/session"]` (MCP) is present → **`SessionChannelRail`** (off-chain atomic Redis Lua balance debit against a pre-funded EIP-3009 deposit channel + monotonic sequence number + HMAC/ECDSA voucher signature; <5ms latency, zero per-call on-chain gas/facilitator round-trip).
     - Else if `PAYMENT-SIGNATURE` / `X-PAYMENT` (HTTP) or `_meta["x402/payment"]` (MCP) is present → **`PerRequestEIP3009Rail`** (wraps existing `x402_services` verify/settle + adds canonical `payTo` enforcement and atomic Redis single-flight replay protection).

#### New Python Module Layout (`app/rails/`)
- `app/rails/types.py` — Pydantic v2 value objects (`RailKind`, `PaymentQuote`, `PaymentCredential`, `VerificationOutcome`, `SettlementReceipt`, `ChannelState`).
- `app/rails/protocol.py` — `PaymentRail` `Protocol` + `PaymentRailRouter`.
- `app/rails/eip3009.py` — `PerRequestEIP3009Rail` (delegates to `app/x402_services.py` + `app/challenge_cache.py` + canonical `payTo` guard + Redis replay lock).
- `app/rails/session_channel.py` — `SessionChannelRail` (Redis Lua atomic debit/credit/close + on-chain EIP-3009 funding/final settlement).
- `app/rails/routes.py` — Additive router (`POST /sessions/open`, `GET /sessions/{channel_id}`, `POST /sessions/{channel_id}/topup`, `POST /sessions/{channel_id}/close`).

#### Exact Python Interface Specification (`app/rails/types.py` & `app/rails/protocol.py`)

```python
from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable
from pydantic import BaseModel, ConfigDict, Field

RailKind = Literal["eip3009_per_request", "session_channel"]


class PaymentQuote(BaseModel):
    """Canonical server-authored price quote (atomic units only — never float)."""
    model_config = ConfigDict(frozen=True)

    product_id: str
    resource_url: str
    network: str                              # CAIP-2, e.g. "eip155:8453"
    asset: str                                # Token contract, e.g. BASE_USDC
    pay_to: str                               # Canonical cashier (validated against settings)
    amount_atomic: int = Field(ge=0)          # Integer USDC atomic units (10_000 = $0.01)
    decimals: int = 6
    description: str
    payment_required_header: str              # Base64 x402 v2 wire header
    session_channel_supported: bool = True


class PaymentCredential(BaseModel):
    """Normalized inbound payment proof extracted from HTTP headers, MCP _meta, or A2A."""
    model_config = ConfigDict(frozen=True)

    rail: RailKind
    raw_signature: str | None = None          # PAYMENT-SIGNATURE / X-PAYMENT
    channel_id: str | None = None             # X-X402-Session channel identifier
    channel_nonce: int | None = None          # Monotonic per-channel sequence number
    channel_voucher_sig: str | None = None    # Signed debit voucher (EIP-712 / Ed25519)
    idempotency_key: str | None = None
    transport: Literal["http", "mcp", "a2a"] = "http"


class VerificationOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    is_valid: bool
    rail: RailKind
    payer: str | None = None
    proof_fingerprint: str | None = None      # SHA-256 of credential + challenge
    invalid_reason: str | None = None
    remaining_balance_atomic: int | None = None  # Populated for session_channel


class SettlementReceipt(BaseModel):
    model_config = ConfigDict(frozen=True)

    settled: bool
    rail: RailKind
    network: str
    asset: str
    amount_atomic: int = Field(ge=0)
    payer: str | None = None
    tx_hash: str | None = None                # On-chain tx hash (eip3009) or channel settlement tx
    channel_id: str | None = None             # Session channel ID (session_channel)
    channel_nonce: int | None = None
    remaining_balance_atomic: int | None = None
    raw_settlement: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    replayed: bool = False                    # True when served from idempotency cache


@runtime_checkable
class PaymentRail(Protocol):
    """Unified payment rail contract for per-request EIP-3009 and prepaid session channels."""

    @property
    def rail_kind(self) -> RailKind: ...

    def can_handle(self, credential: PaymentCredential) -> bool: ...

    async def build_challenge(self, quote: PaymentQuote) -> dict[str, Any]:
        """Return rail-specific challenge metadata merged into 402/MCP PaymentRequired."""
        ...

    async def verify(
        self,
        credential: PaymentCredential,
        quote: PaymentQuote,
    ) -> VerificationOutcome:
        """Verify canonical payTo, network, asset, amount_atomic, signature, and replay state."""
        ...

    async def settle(
        self,
        credential: PaymentCredential,
        quote: PaymentQuote,
        *,
        verification: VerificationOutcome,
    ) -> SettlementReceipt:
        """Finalize charge (on-chain EIP-3009 settle OR atomic Redis Lua channel debit)."""
        ...

    async def abort_claim(
        self,
        credential: PaymentCredential,
        quote: PaymentQuote,
    ) -> None:
        """Release any in-flight replay/debit hold if upstream execution fails before settle."""
        ...
```

#### Exact Injection Points for `PaymentRail`
1. **City & Due Diligence Routes (`app/city_compliance/paid_delivery.py:deliver_paid_city_report`):** Replace direct `verify_payment` / `settle_payment` callables with `rail_router.verify(...)` → upstream fetch → `rail_router.settle(...)` (with `abort_claim` on upstream 503). Covers all 20 cities (`/us/{code}/property-check`), `/mn/property-check`, and `/agent/property-due-diligence` in one seam!
2. **Pre-settle HTTP Routes (`app/main.py:base_tx_decision`, `app/diligence_routes.py:diligence_pack_post`, `app/main.py:purchase_composite`, `app/main.py:demo_paid_resource`):** Extract `PaymentCredential` via shared helper `extract_http_credential(request)` and invoke `rail_router.verify` + `rail_router.settle`.
3. **Policy Check (`app/policy_check_routes.py`, `app/mcp_x402_payment.py`):** Feed `PaymentCredential(idempotency_key=...)` into `rail_router` so both rails share claim-fenced idempotency.
4. **MCP Tools (`app/mcp_payments.py`, `app/mcp_x402_payment.py`):** Check `ctx.request_context.meta` for `x402/session` before falling back to `x402/payment`.
5. **Catalog & Manifests (`app/payment_rails.py`, `app/agent_surface.py`):** Advertise `session_channel` alongside `x402_coinbase` (and remove dead `stripe` rail).
6. **Ledger & Delivery (`app/swarm/ledger_writer.py`, `app/delivery_store.py`):** Add optional `rail: RailKind = "eip3009_per_request"` and `channel_id: str | None = None` fields (additive, backward-compatible with existing ledger readers and `ledger_quality.py`).

#### TypeScript Seam Additions (`dashboard/src/types/api.ts`)

```ts
export type PaymentRailKind = "eip3009_per_request" | "session_channel";

export interface SessionChannelSummary {
  channel_id: string;
  payer: string;
  network: string;
  asset: string;
  deposited_atomic: string;      // BigInt-safe decimal string
  spent_atomic: string;
  remaining_atomic: string;
  nonce: number;
  status: "open" | "closing" | "closed" | "expired";
  expires_at: string;
}

export interface RailTelemetryBreakdown {
  rail: PaymentRailKind;
  settled_count: number;
  volume_atomic: string;
  p50_latency_ms: number;
  p95_latency_ms: number;
  error_rate: number;
}
```

---

### 7.2 `TelemetryHooks` Abstraction Seam (Prompt 1.3: OpenTelemetry GenAI Observability)

**Non-Blocking & Cold-Start Constraints:**
- **Zero import-time OTel SDK initialization:** `opentelemetry-sdk` / OTLP gRPC/HTTP exporters MUST be imported lazily inside `_lifespan` (`app/main.py:72`) ONLY when `OTEL_ENABLED=true` (default `false`), keeping cold-start overhead at `0ms` when disabled and preventing test collection latency regressions.
- **Pure ASGI middleware (NOT `BaseHTTPMiddleware`):** Avoid Starlette's `BaseHTTPMiddleware` body-buffering and SSE streaming pitfalls (especially for `GET /events` and `/mcp-sse/sse`). Register the OTel ASGI middleware **inside** `TrustedProxyHeadersMiddleware` (so it sees canonical client IP) and **outside** `_InstrumentedPaymentMiddleware` (or wrap the ASGI app directly) so 402 challenges, 422s, and 200 settlements all share one trace context (`traceparent`).
- **Async-safe exporting:** Use `BatchSpanProcessor` (bounded queue, e.g. `max_queue_size=2048`, `schedule_delay_millis=5000`) and `PeriodicExportingMetricReader` (`export_interval_millis=30000`) on background daemon threads; `TelemetryHooks` methods are strictly fire-and-forget and NEVER raise into payment or tool execution paths.
- **Low-cardinality attributes only:** Follow OpenTelemetry GenAI Semantic Conventions (`gen_ai.system`, `gen_ai.operation.name`, `gen_ai.tool.name`, `gen_ai.tool.call.id`) + custom `x402.*` namespace (`x402.rail`, `x402.network`, `x402.product_id`, `x402.stage`, `x402.outcome`, `x402.amount_atomic`). Never attach raw `address`, `PAYMENT-SIGNATURE`, `agent_id`, or `tx_hash` as metric labels (spans may carry hashed `payer_fp` / `tx_hash` attributes only).

#### Exact Python Interface Specification (`app/telemetry/hooks.py`)

```python
from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Literal, Protocol, runtime_checkable
from pydantic import BaseModel, ConfigDict

from app.rails.types import PaymentQuote, RailKind, SettlementReceipt, VerificationOutcome

TelemetryStage = Literal[
    "challenge_build",
    "verify",
    "replay_lock",
    "upstream_fetch",
    "settle",
    "ledger_write",
    "mcp_tool",
    "a2a_rpc",
]


class TelemetryConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    service_name: str = "x402-mcp"
    otlp_endpoint: str | None = None
    otlp_protocol: Literal["http/protobuf", "grpc"] = "http/protobuf"
    sample_ratio: float = 1.0
    export_timeout_ms: int = 5000


@runtime_checkable
class TelemetryHooks(Protocol):
    """Non-blocking observability seam bridged to OpenTelemetry GenAI + x402_latency."""

    def start_span(
        self,
        name: str,
        *,
        stage: TelemetryStage,
        attributes: dict[str, str | int | float | bool] | None = None,
    ) -> AbstractContextManager[Any]:
        """Return a no-op or OTel span context manager; never raises."""
        ...

    def record_challenge(
        self,
        *,
        product_id: str,
        network: str,
        rail: RailKind,
        cache_hit: bool,
        client_class: str,
    ) -> None: ...

    def record_verification(
        self,
        *,
        quote: PaymentQuote,
        outcome: VerificationOutcome,
        duration_s: float,
    ) -> None: ...

    def record_settlement(
        self,
        *,
        quote: PaymentQuote,
        receipt: SettlementReceipt,
        duration_s: float,
    ) -> None: ...

    def record_mcp_tool_call(
        self,
        *,
        tool_name: str,
        tier: str,
        paid: bool,
        outcome: Literal["ok", "quota_exceeded", "payment_required", "error"],
        duration_s: float,
    ) -> None: ...

    def record_upstream_call(
        self,
        *,
        provider: str,
        city_code: str | None,
        status: Literal["ok", "degraded", "error"],
        duration_s: float,
    ) -> None: ...

    def shutdown(self) -> None:
        """Flush batch processors during FastAPI _lifespan shutdown."""
        ...
```

#### Exact Injection Points for `TelemetryHooks`
1. **Lifespan bootstrap (`app/main.py:72-121`):** Initialize `configure_telemetry(settings)` on startup (returns `NoopTelemetryHooks` when `OTEL_ENABLED=false`) and call `telemetry_hooks.shutdown()` in the `finally:` block.
2. **HTTP Request Envelope (Pure ASGI wrapper in `app/main.py`):** Extract W3C `traceparent`/`tracestate`, create root HTTP span, propagate `trace_id`/`span_id` into `app/logging_config.py:JSONFormatter` via `contextvars` so Render JSON logs correlate with OTel traces.
3. **MCP Tool Decorator Seam (`app/mcp_server.py:178-192` `_execute_tool` + `app/mcp_x402_payment.py` + `app/mcp_payments.py`):** Wrap every MCP tool call with GenAI span `gen_ai.operation.name = "execute_tool"` and `gen_ai.tool.name = tool_name`, emitting `record_mcp_tool_call(...)`.
4. **Payment Rail Seam (`app/rails/protocol.py` `PaymentRailRouter`):** Automatically emit `challenge`, `verify`, `replay_lock`, and `settle` spans + metrics (`x402.settlements.total`, `x402.settlement.amount_atomic`, `x402.stage.duration_seconds`) for BOTH `PerRequestEIP3009Rail` and `SessionChannelRail`.
5. **Existing Latency Ring Buffer Bridge (`app/x402_latency.py:29-42`):** Have `record_seconds(bucket, stage, seconds)` continue feeding `/stats` in-process percentiles while optionally mirroring into OTel histograms so existing dashboards never regress.
6. **A2A JSON-RPC (`app/a2a_rpc.py:handle_jsonrpc`):** Wrap `message/send`, `tasks/get`, `tasks/cancel` with `a2a.method` and `a2a.skill_id` span attributes.
7. **TypeScript Telemetry Read Seam (`dashboard/src/types/api.ts`):** Extend `TelemetryResponse` with optional `rails?: RailTelemetryBreakdown[]` and `otel?: { enabled: boolean; exporter: string; active_spans_dropped: number }` so Mission Control renders dual-rail and OTel health without breaking older backends.

---

## 8. Pre-Flight Checklist Before Prompt 1.2

- [ ] Merge or reconcile open PR #951 (`feat/online-presence-enhancement`) and verify canonical `payTo` guard covers ALL `accepts[]` entries and `POST /settle`.
- [ ] Sync local `.venv` with `requirements.txt` (`svix>=1.0.0`) so unfiltered `pytest` runs all 118 test modules.
- [ ] Resolve P0-02 (`/verify` & `/settle` public proxy exposure), P0-03 (`app/mcp_payments.py` silent `DEFAULT_PAY_TO` fallback), and P0-05 (`a2a_fulfillment_lock` fail-open).
- [ ] Decide on `add-only.yml` branch strategy: land `app/rails/` and `app/telemetry/` new modules first (green `add-only-ok`), then land minimal wiring commits in a single operator-approved PR.
