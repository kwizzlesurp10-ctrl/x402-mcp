# x402-mcp project changes (isolated scope)

This file documents deltas **only** within this repository (`x402-mcp/`).

## Ledger vs on-chain reconcile + sale-watch chain primary (2026-12-09)

- **Root cause:** `/ledger/revenue` only records settlements on this host; sibling storefronts sharing `payTo` never append rows. Sale-watch used a ~2h block window at the wrong blocks/hour ratio, so chain scans missed older shared-payTo transfers.
- **`GET /ledger/reconcile`:** read-only diff of Base USDC `Transfer` logs vs ledger rows (`missing_from_ledger`, source-service hint).
- **sale-watch:** 14d bootstrap (timestamp binary search + cursor), chain-primary merge, duplicate tx skip on ledger append, `SALE_WATCH_DRY_RUN` helper script.
- Tests: `tests/test_ledger_chain_reconcile.py`, `tests/test_sale_watch_cursor.py`.

If this clone sits inside a larger parent workspace, use this manifest for goal
verification instead of a repo-wide `git status` of the parent tree.

## Smithery listing retired — connect directly (2026-10-20)

- Smithery shuts down on **2026-10-31**: `*.run.tools` (incl. `x402-mcp--kwizzlesurp10.run.tools`), `server.smithery.ai`, the Smithery CLI, Connect and Toolbox stop working
- `README.md`: removed Smithery badge, `npx @smithery/cli install` and `smithery mcp add` instructions; added direct-connect Quickstart for `https://x402-mcp.onrender.com/mcp` (generic `mcp.json`, Claude Code, Claude Desktop via `mcp-remote`) plus server/agent card links
- `app/agent_surface.py` `llms_txt()`: header points at the direct MCP URL instead of the Smithery listing
- `tests/test_readme.py`: asserts direct-connect instructions and that Smithery install paths are gone
- Unchanged (possible later cleanup): Smithery CORS/host allowances in `app/main.py` and `app/mcp_server.py`, `smithery.yaml`, `smithery.remote-config.json`

## P1: Lock stats/operator surfaces + agent identity (2026-10-19)

Agent ids are the only key to an agent's quota, Pro tier and prepaid credits,
so publishing them let anyone act as those agents.

- New `app/operator_auth.py`: `is_operator` / `require_operator` (Bearer
  `OPERATOR_TOKEN` or `X-Operator-Token`, `hmac.compare_digest`, fails closed
  when unset) and `redact_agent_ids` (stable `agt_<sha256[:12]>` labels).
- `GET /stats`: public callers get `summary` aggregates + `config` and an empty
  `agents` list (`scope: "public"`); the per-agent list is operator-only.
- `GET /quota/{agent_id}`: operator-only and now fails closed when
  `OPERATOR_TOKEN` is unset (was open).
- `GET /events` SSE and `GET /swarm/runs`: agent ids redacted for non-operators.
- `POST /pulse/publish` and `POST /swarm/run`: operator token required on top of
  the existing `DASHBOARD_ACTIONS` / `SWARM_ENABLED` gates.
- `/dashboard/legacy` (and the SPA fallback) no longer render `OPERATOR_TOKEN`
  into public HTML; the legacy terminal reads it from `localStorage.x402_op_token`.
- MailRail operator guard uses the same constant-time compare.
- desktop-admin sends its stored operator token on `/stats`.
- Unchanged and public: `/health`, `/doctor`, paid 402 routes, `/ledger/*`.
- Tests: `tests/test_operator_surfaces.py`.

## Direct x402 Facilitator Endpoints (/verify, /settle, /supported, /facilitator) (2026-10-11)

- Exposed standard x402 Facilitator endpoints directly in `app/main.py`:
  - `POST /verify` & `POST /facilitator/verify`: Validates buyer payment authorization against payment requirements. Accepts both standard x402 JSON (`paymentPayload`, `paymentRequirements`) and base64 wire headers (`payment_signature`, `payment_required`).
  - `POST /settle` & `POST /facilitator/settle`: Executes on-chain settlement via the server's configured relayer / CDP, dispatches MailRail receipts on success, and returns transaction hashes.
  - `GET /supported` & `GET /facilitator/supported`: Returns supported settlement kinds, networks, and tokens.
  - `GET /facilitator`: Service catalog and health endpoint returning active endpoints and documentation links, preventing 404s on facilitator base path.
- Implemented `facilitator_supported`, `facilitator_verify`, `facilitator_settle`, and `_parse_facilitator_input` in `app/x402_services.py`.
- Added unit tests in `tests/test_facilitator_endpoints.py`.


## A2A Discovery & AP2 Protocol Expansion (2026-09-29)

- Aligned with Google Agent Payments Protocol (AP2 v1): declared `AP2_EXTENSION_URI` in `app/agent_surface.py` under `capabilities.extensions` alongside `a2a-x402`, with `stateTransitionHistory: True`
- Enriched `us-rental-diligence-pack` skill schema with explicit multi-city input properties
- Added active A2A Agent Card discovery module `app/a2a_discovery.py` with URL candidate normalization, SSRF protection (`app.ssrf_guard`), extension inspection, payment rail extraction, and fail-closed resolution
- Registered new MCP tool `a2a.resolve_card` in `app/tools_registry.py` and FastMCP in `app/mcp_server.py`; bumped `TOOL_COUNT` from 19 to 20
- Synchronized `README.md` (`20 MCP tools`, `a2a.*` domain routing, tools table)
- Added zero-spend CDP Bazaar preflight validation CLI `scripts/validate_bazaar_endpoint.py`
- Added comprehensive unit tests in `tests/test_a2a_discovery.py` and AP2 extension assertion in `tests/test_agent_surface.py`

## Wallet rotation + `.keys` gitignore (2026-09-20)

- Generated new hot-buyer and cold-receive keypairs after prior `.keys/*.key` files were public on GitHub
- Sole cashier / `DEFAULT_PAY_TO` is now `0x05e1720bB82F86B5bc7940a99FDC702E32256357` (pinned in `smithery.yaml`, `render.yaml`, docs, CI)
- Private key files removed from git tracking; `.gitignore` keeps `.keys/**` local (README exception only)
- Prior receive/buyer addresses retired in `tests/test_payto_single_cashier.py`

## MN property-check buyer match accuracy (2026-09-18)

- `app/mn_compliance.py` USPS-normalizes street queries (Avenue→AVE, North→N), prefers an exact parcel over a prefix mash, joins unlicensed violations via CaseViolations.`Display`, and exposes `match` + `violation_cases.open`/`abated`
- Discovery/OpenAPI example APN aligned to the live sample parcel `1602924320087`
- `/llms.txt` and `/.well-known/x402` `what` text document sample-vs-paid and ambiguous prefix hits
- Guards in `tests/test_mn_compliance.py`, `tests/test_city_compliance.py`, `tests/test_agent_surface.py`
- `match.ambiguous` is distinct APNs (else normalized address), not license-row count; unlicensed `Display` prefers exact before prefix; cache rebinds `address_queried` / `match.query` per caller
- Dotted compass tokens (`N.E.` / `S.E.` / `N.W.` / `S.W.`) collapse to `NE|SE|NW|SW` before remaining dots are stripped, so those queries do not 200 as `unlicensed`

## Sole cashier pin (2026-09-13)

- `smithery.yaml` default + exampleConfig and `render.yaml` `X402_PAY_TO_ADDRESS` pin the sole cashier
- `tests/test_payto_single_cashier.py` rejects retired receive prefixes and asserts Smithery + Render match `DEFAULT_PAY_TO`
- `/doctor` `pay_to` check now FAILs when the configured receive wallet is not the sole cashier
- `X402_PAY_TO_ADDRESS` is stripped on load — Render's env textarea was appending ` \\n` and poisoning uncached 402s

## Doc + dashboard accuracy sync (2026-09-13)

- Pulse list price docs aligned to live `$0.05` and pinned purchase URL `d22bbf5f3c4b4666a6f80980c7bc7c50` (`README.md`, `MEMORY.md`, `docs/USER-GUIDE.md`, `docs/SELLER-STOREFRONT.md`, `docs/DEPLOY-PLAN.md`, `deployment/seller.env.example`)
- MCP tool count docs aligned to `TOOL_COUNT` = 22; removed stale `commerce.stripe_checkout` MCP claims (Stripe remains HTTP-only: `POST /stripe/checkout`)
- `dashboard/src/components/BazaarResourceExplorer.tsx` — live API-driven catalog; removed fabricated third-party listings and dead Pulse product id

## Application (`app/`)

| File | Purpose |
|------|---------|
| `main.py` | FastAPI: `/health`, `/.well-known/mcp`, `/upgrade`, `/quota/{id}`, MCP mount |
| `mcp_server.py` | 10 MCP tools, preemptive quota via `_execute_tool(resolved)` |
| `x402_services.py` | x402 SDK buyer/seller flows, verify+settle revenue paths |
| `commerce.py` | Tiers, quota, rate limits, tool credits, meta envelope |
| `config.py` | Env-based settings (wallet, facilitator, tier prices) |
| `models.py` | Pydantic tool I/O + `ResponseMeta` |
| `manifest.py` | `/.well-known/mcp` tier + tool catalog |

## Tests (`tests/`)

- `test_commerce.py` — quota, 429, credits, meta
- `test_manifest.py` — HTTP endpoints including `/upgrade`
- `test_mcp_tools.py` — MCP wrapper, agent_id consistency, pro activation
- `test_mcp_stdio.py` — stdio `call_tool` transport for 4 tools
- `test_x402_services.py` — discovery, probe, wallet guard
- `test_pay_and_fetch_e2e.py` — mocked pay-and-fetch E2E

## Scripts & docs

- `scripts/verify_goal.py` — verification plan evidence capture
- `scripts/vercel_connect_token.py` — Vercel Connect token for the `huggingface.co/x402-mcp` MCP connector (OIDC env or CLI fallback), `--verify` smoke-tests tools/list
- `scripts/seed_purchase.py` — one-shot $0.01 seed buy mirroring `roles.py::treasurer_buy` (sole spender `x402_services.pay_and_fetch` with a hard `max_price_usdc` cap → `ledger_writer.record_spend`); default target is the proven Tavily x402 search endpoint on Base mainnet
- `run_stdio.py` — MCP stdio entry
- `docs/runbook.md`, `docs/architecture.md`
- `docs/swarm/PROFIT_ORCHESTRATOR.md` — operator-supplied profitability swarm spec v1.0 (2026-07-16)

## Swarm pipeline fixes (2026-07-16)

- `app/x402_services.py::parse_amount_atomic` — tolerant Bazaar `accepts[].amount` parsing (decimal-USDC strings like `"0.016"` no longer crash discovery); used by the discovery price filter and `roles.py::_parse_accepts`
- `app/swarm/roles.py::treasurer_buy` — POST fallback on 404/405 (no 402 challenge issued, so nothing paid twice); unlocked the first fully settled buy→compose→list cycles
- `app/config.py` — Pulse list price $8.00 → $0.25 (operator-approved reprice toward the ~$0.30 ecosystem average per call)

## Bazaar discoverability + durable quota (2026-07-16)

- Bazaar discovery extension on served 402 challenges: `build_seller_requirements` embeds `resource` info + `extensions.bazaar` (SDK `declare_discovery_extension` with the required `method` injected — the SDK helper alone emits an invalid extension outside its server wrapper) so a settled payment through the CDP facilitator catalogs the endpoint; threaded through composite (`merchant_list`) and Pulse (`publish_pulse_product`) listings via `app/swarm/models.py::purchase_discovery_metadata`; config knobs `BAZAAR_DISCOVERABLE` / `BAZAAR_SERVICE_NAME` / `BAZAAR_SERVICE_TAGS`; tests in `tests/test_discovery_extension.py`
- Revenue-network coherence guard: `resolve_revenue_network()` (explicit `REVENUE_NETWORK` > first CDP network when creds set > default) used by pro-tier and tool-credit builders; `/doctor` FAILS when a public deploy with a receive wallet would serve testnet revenue challenges; tests in `tests/test_revenue_network.py`
- `docs/DEPLOY-PLAN.md` + root `fly.toml` — seller-only public storefront deploy plan (Fly.io + Upstash Redis) ending in the one discoverable settle that triggers Bazaar cataloging
- `RedisQuotaStore` (`app/commerce.py::build_quota_store`): REDIS_URL set + reachable → Redis-backed tier/credits/monthly-quota/Stripe-idempotency persistence; unreachable → loud fallback with reason; `/doctor` and `/stats` now report the ACTUAL live store mode, never the env var; deps `redis>=5` (+ `fakeredis` for tests); tests in `tests/test_redis_quota.py` and dual-backend `tests/test_commerce.py`

## Revenue paths (criteria 3)

1. **Pro tier** — `get_pro_upgrade_requirements` → pay → `activate_pro_tier` (verify + settle)
2. **Per-use credits** — `get_tool_credits_requirements` → pay → `purchase_tool_credits` (verify + settle); credits consumed when monthly quota exceeded
3. **HTTP upgrade** — `GET /upgrade` documents payment flow (no 404)

## 2026-07-10 — hermetic tests + operator dashboard

- **Fixed all 17 failing tests** (root cause: `x402` SDK not installed in the active env → `pip install -e ".[dev]"`).
- **Hermetic test backend** (`tests/conftest.py`): session-scoped mock x402 facilitator (`/facilitator/supported`) + CDP discovery (`/discovery/resources`) on localhost. Wired via `X402_FACILITATOR_URL`/`CDP_DISCOVERY_URL` env vars (inherited by stdio subprocess tests) and by patching the in-process `settings` singleton. `X402_LIVE_TESTS=1` bypasses the mock.
- `test_get_payment_requirements_public_url` now uses the local `probe_402_url` fixture instead of httpbin.org.
- **Operator dashboard** (`app/dashboard.py`, route `GET /dashboard`, `/` redirects there): fintech-terminal UI polling `/health`, `/quota/{agent}`, `/.well-known/mcp`, `/upgrade` every 5s. Block-character quota meters, 10-tool matrix, revenue paths, live event tape. Inline CSS/JS, no build step.
- New `tests/test_dashboard.py` (4 tests) keeps the UI under test discipline.
- Result: **54 passed, 0 failed** (20 evidence tests skip by design until `capture_goal_evidence` artifacts exist).

## 2026-07-18 — QMA(2) dual-witness verification ("Arthur & the Merlins")

- `app/swarm/qma.py` — QMA(2)-inspired verification layer for the swarm. A lead
  verifier ("Arthur") cross-checks two ISOLATED specialist witnesses ("Merlin-1"
  Optimistic Explorer, "Merlin-2" Skeptical Auditor) that never share context.
  Deterministic, inspectable core (data-honesty convention): clusters critical
  claims, computes an **agreement ratio** over the union of critical elements,
  an **entanglement score** (0–100; high = suspiciously copied wording, dampens
  confidence + warns), detects contradictions (contested groups), runs pluggable
  soundness validators, and synthesises a merged solution with a confidence
  score, run-derived KPIs (risk-reduction figure is MODELLED with its assumption
  stated), validation steps ("edges"), and a rollback plan. Accepts only on
  ≥80% completeness AND soundness; else iterates (fresh isolated witnesses) up to
  `max_rounds`. Witness production is a pluggable `WitnessProducer`; a thin
  `llm_witness_producer` (temp 0.1, isolated prompts) keeps the LLM/network
  dependency out of the deterministic core.
- `tests/test_qma.py` (10 tests) — agreement/accept, contradiction→reject,
  low-completeness→iterate, high-entanglement penalty, validator soundness,
  computed KPIs, async producer, isolation + exactly-two-Merlin enforcement.

## 2026-07-18 — CDP description-limit safeguard

- `app/x402_services.py::_clamp_description` (+ `CDP_MAX_DESCRIPTION_CHARS=500`)
  clamps the resource description centrally in `build_seller_requirements`, on
  every CDP-facing path (`ResourceConfig.description`, `PaymentRequired.error`,
  and `ResourceInfo.description`). Prompted by paid discoverability intel: the
  CDP Facilitator rejects BOTH verify and settle when a description exceeds 500
  chars, which would silently break discovery AND revenue. The composite
  listing's description embeds a user-supplied `topic`, the one unbounded path.
  Tests in `tests/test_discovery_extension.py` (clamp + short-passthrough).

## 2026-07-18 — semantically dense served descriptions (retrieval optimization)

- Enriched the resource descriptions CDP Bazaar semantic search indexes, leading
  with what each endpoint does + inputs + output shape using concrete nouns an
  agent would query (truthful, computed-from-real-sources; now safe under the
  500-char clamp): Pulse (`app/swarm/publisher.py`) = Base mainnet settlement
  intelligence for pricing x402/USDC micropayments (block, gas/base+priority
  fee, ETH price, ETH & ERC-20/USDC transfer settlement cost, JSON/GET);
  composite (`app/swarm/roles.py`) = x402-sourced cited Markdown research report
  synthesized from N paid upstream sources; `mn_compliance` = Minneapolis
  rental-license compliance by street address, JSON output.

## 2026-08-02 — dashboard fixes + superseded-listing prune

Found by looking at the deployed page rather than by a failing test:

- `app/dashboard.py` — `#p-store` had a `<section>` but no `grid-area` rule, so
  the Storefront panel fell into implicit grid placement instead of its own row.
  Added `store`/`dist` areas; `tests/test_dashboard.py` now asserts every
  `<section id="p-...">` has a matching rule.
- `app/dashboard.py` — the tool-credits panel rendered "undefined → undefined":
  it read `tc.payment_tool`/`tc.purchase_tool` while `/upgrade` returns
  `x402_payment_tool`/`x402_purchase_tool`. The new test pins the field names
  against the live `/upgrade` payload so a rename fails in CI, not on the page.
- `app/dashboard.py` — new **Distribution** panel polling the public GitHub API
  client-side (CORS-open, no token) for the outreach threads tracked in
  `.github/workflows/thread-watch.yml`. Renders only structured fields via
  `textContent` — never a fetched title or comment body — so content from repos
  we do not control cannot inject markup. 60s cadence, skipped while hidden.
- `app/dashboard.py` — quota panel gained a registered-agent picker off
  `/stats`, surfacing that the tier system is live (52 real ids) while being
  honest that every one of them is still at 0 calls.
- `app/swarm/registry.py::prune_superseded` + `PULSE_TOPIC_PREFIX` in
  `app/swarm/publisher.py` — republishing onto a *fresh* id (the manual
  `POST /pulse/publish` escape hatch) leaves the previous row behind, and
  production had accumulated **15 near-identical Pulse listings**, only one of
  which had earned anything. Pruning runs at boot from `restore_pinned_listing`
  and only drops a row when it is not the pinned id, is in the same topic
  family, has earned nothing, and is still `listed` — so the cataloged listing,
  anything with revenue, any sold row, and any composite are all untouchable.
  `tests/test_registry_prune.py` pins each of those four guarantees.
