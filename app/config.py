"""Application configuration."""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8402
    upgrade_url: str = "http://localhost:8402/upgrade"
    public_base_url: str = "http://localhost:8402"
    # Extra Host header values for MCP DNS-rebinding protection (comma-separated).
    mcp_allowed_hosts: str = ""
    # Extra Origin header values for MCP DNS-rebinding protection (comma-separated).
    mcp_allowed_origins: str = ""

    # CORS. CORS_ALLOWED_ORIGINS (comma-separated, exact origins) replaces the
    # built-in dashboard/landing allowlist when set; CORS_EXTRA_ORIGINS appends.
    # "*" is never accepted here. MCP_CORS_ORIGINS overrides the MCP transport
    # allowlist (defaults to the main allowlist + MCP_ALLOWED_ORIGINS); set it
    # to "*" only to deliberately allow every browser origin on /mcp.
    cors_allowed_origins: str = ""
    # Reverse proxies allowed to set X-Forwarded-For / X-Forwarded-Proto (and,
    # with TRUST_FORWARDED_HOST, X-Forwarded-Host). Comma-separated IPs/CIDRs.
    # Unset = trust none, except on Render (RENDER env set) where the private
    # RFC1918 ranges are trusted because Render publishes no proxy IP list.
    # "*" is rejected: it lets any client spoof its IP past the rate limiter.
    trusted_proxies: str = ""
    cors_extra_origins: str = ""
    cors_extra_headers: str = ""
    mcp_cors_origins: str = ""

    free_tier_monthly_quota: int = 500
    free_tier_rate_limit_per_min: int = 10
    pro_tier_monthly_quota: int = 50_000
    pro_tier_rate_limit_per_min: int = 120
    pro_tier_price: str = "$29.00"

    tool_credit_pack_size: int = 100
    tool_credit_pack_price: str = "$1.00"

    # REQUIRED bearer token for every operator surface (/quota, /stats agent
    # list, /pulse/publish, /swarm/run, MailRail, ...). When unset those routes
    # fail closed with 503 and startup logs an error. Set
    # REQUIRE_OPERATOR_TOKEN=true to refuse to start at all without it.
    operator_token: str | None = None
    require_operator_token: bool = False

    # Redis-ready: set REDIS_URL to migrate from in-memory stores.
    redis_url: str | None = None
    # When True (default) and REDIS_URL is set, MCP commerce verify+settle requires a
    # reachable Redis for cross-worker dedup + attempt state. If Redis is down, MCP
    # commerce fails closed (402) instead of settling without coordination.
    mcp_commerce_redis_strict: bool = True

    # A2A: when True and REDIS_URL is set with a live connection, persist tasks under
    # ``a2a:task:*`` with TTL ``a2a_task_ttl_seconds``. When False or Redis is
    # unavailable, tasks stay in-process only (same as pre-durability behavior).
    a2a_task_store_redis: bool = True
    a2a_task_ttl_seconds: int = 604_800  # 7 days
    # When True (default), Redis errors while durable mode is active do not fall back
    # to in-module memory for the authoritative store (fail closed vs stale shadow).
    a2a_task_store_redis_strict: bool = True

    # External A2A agent card fetch cache (stable discovery metadata only).
    a2a_discovery_cache_ttl_seconds: int = 300
    a2a_discovery_cache_max_entries: int = 256

    # Re-use a facilitator-backed x402ResourceServer per network for warm HTTP pools.
    x402_resource_server_ttl_seconds: float = 300.0

    # Upstash Advanced Analytics pipeline
    upstash_redis_rest_url: str | None = None
    upstash_redis_rest_token: str | None = None

    # Buyer (hot) — only used for pay_and_fetch spends. Never use cold receive key here.
    evm_private_key: str | None = None
    svm_private_key: str | None = None
    # Signing-key source: "env" (default, deprecated) | keychain/hardware (pluggable).
    key_provider: str = "env"

    # Seller (cold receive) — on-chain payTo for revenue. Prefer separate from buyer.
    # Live cashier is 0x0d25A44f74868eCE53B305C97139CF4B62963410 (DEFAULT_PAY_TO).
    x402_pay_to_address: str | None = None

    @model_validator(mode="after")
    def _public_upgrade_url(self) -> "Settings":
        """Do not advertise localhost once PUBLIC_BASE_URL is a real origin.

        Render sets PUBLIC_BASE_URL and leaves UPGRADE_URL unset, so the field
        default leaked http://localhost:8402/upgrade into every tool meta block.
        """
        local_upgrade = "http://localhost:8402/upgrade"
        base = (self.public_base_url or "").strip().rstrip("/")
        if self.upgrade_url == local_upgrade and base and not base.startswith(
            ("http://localhost", "http://127.0.0.1")
        ):
            self.upgrade_url = f"{base}/upgrade"
        return self

    @field_validator("x402_pay_to_address", mode="before")
    @classmethod
    def _strip_pay_to_address(cls, value: object) -> str | None:
        """Render's env textarea appends a trailing newline; bake that into payTo and CDP rejects."""
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped or None
    # Base Network Pulse synthesis inputs (real data sources).
    base_rpc_url: str = "https://mainnet.base.org"
    eth_price_url: str = "https://api.coinbase.com/v2/prices/ETH-USD/spot"
    pulse_depth: int = 12  # blocks sampled per pulse
    # List price for a synthesized Pulse report. $8.00 -> $0.25 on 2026-07-16,
    # then -> $0.05 on 2026-07-22. The $0.25 step assumed a ~$0.30 ecosystem
    # average; measuring the CDP catalog instead (24,788 resources) put the
    # median paid call at $0.014, with ~90% at or under $0.10 — so $0.25 was
    # top-decile pricing, not average. The Pulse costs ~$0 to produce (free RPC
    # + spot price), so volume is worth more here than margin. $0.05 sits in
    # the dense part of the distribution while staying above the sub-cent floor.
    pulse_price: str = "$0.05"
    # Pin the Pulse listing to a fixed product_id so its purchase URL survives a
    # restart. Discovery catalogs (CDP Bazaar) index the URL, which embeds the
    # id — on an ephemeral host a fresh uuid per boot would strand every indexed
    # buyer on a 404. Set to a hex id to enable boot-time republish; empty = off.
    pinned_pulse_product_id: str = ""
    # How old a restored pinned listing may be before startup rebuilds its
    # report. Without this the durable registry would freeze one boot's Pulse
    # forever and keep selling it as live. 0 disables the refresh.
    pinned_pulse_max_age_seconds: int = 900

    # Host OS monitoring (mission control): sampling cadence + health thresholds.
    os_monitor_enabled: bool = True
    os_monitor_interval_seconds: float = 15.0
    os_monitor_history_size: int = 720  # ~3h of samples at 15s cadence
    os_cpu_warn_pct: float = 75.0
    os_cpu_crit_pct: float = 90.0
    os_mem_warn_pct: float = 80.0
    os_mem_crit_pct: float = 92.0
    os_disk_warn_pct: float = 85.0
    os_disk_crit_pct: float = 95.0

    x402_facilitator_url: str = "https://x402.org/facilitator"
    x402_default_network: str = "eip155:84532"
    # Network for revenue challenges (pro tier / tool credits). None resolves
    # via x402_services.resolve_revenue_network(): first CDP network when CDP
    # creds are set, else x402_default_network. Guards against a public deploy
    # selling real quota for free testnet USDC on the Sepolia default.
    revenue_network: str | None = None
    x402_default_price: str = "$0.01"
    # Buyer HTTP timeout; mainnet settlement via a facilitator can take 30-60s,
    # so keep this comfortably above the default httpx timeout.
    x402_http_timeout: float = 90.0

    # CDP Secret API keys (faucet + CDP facilitator auth for Bazaar indexing)
    cdp_api_key_id: str | None = None
    cdp_api_key_secret: str | None = None

    cdp_discovery_url: str = (
        "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"
    )
    cdp_discovery_search_url: str = (
        "https://api.cdp.coinbase.com/platform/v2/x402/discovery/search"
    )

    # Bazaar discoverability: when a 402 challenge is built with a resource_url,
    # embed the bazaar discovery extension + service metadata so a settled
    # payment through the CDP facilitator catalogs the endpoint in the Bazaar.
    bazaar_discoverable: bool = True
    # Facilitator-side limits (specs/extensions/bazaar.md): name <= 32 printable
    # ASCII chars; <= 5 tags, each <= 32 chars. Violations are silently dropped.
    bazaar_service_name: str = "x402 MCP Storefront"
    bazaar_service_tags: str = "base,intelligence,x402,data"

    # Coinbase CDP facilitator (required to verify/settle x402 on Base mainnet;
    # x402.org only settles `exact` on Base Sepolia). Ed25519 API key from the
    # CDP portal — rotate any key that has ever been shared in plaintext.
    cdp_facilitator_url: str = "https://api.cdp.coinbase.com/platform/v2/x402"
    # Networks routed to the CDP facilitator when CDP creds are set (comma-sep).
    cdp_networks: str = "eip155:8453"

    # Mission-control dashboard: gate POST /seller/requirements (default read-only)
    dashboard_actions: bool = False

    # Honour X-Forwarded-Host / X-Forwarded-Proto when building signed resource
    # URLs for 402 challenges. Off by default: those headers land in a catalog
    # once, so a caller must not choose them unless a trusted proxy is in front.
    trust_forwarded_host: bool = False

    # Swarm Agency: buy cheap upstream x402 services, compose, resell the composite.
    swarm_enabled: bool = False
    swarm_markup: float = 3.0  # composite price = cost basis * markup
    swarm_min_price_usdc: float = 0.01  # price floor for a composite product
    swarm_max_upstream_calls: int = 3  # max upstream buys per run
    # Whether a cycle may spend on upstream inputs. Off by default: measured
    # composite runs carried a real cost basis and then did not sell (LTV:CAC
    # 1.35 against a 3.0 target), while the Pulse product reads free Base RPC
    # and spot data, so its unsold inventory costs nothing and every sale is
    # ~100% margin. A cycle with paid inputs off synthesizes instead of buying.
    swarm_allow_paid_inputs: bool = False
    # Comma-separated fallback upstream x402 URLs used when Bazaar discovery is empty.
    swarm_upstream_urls: str = ""
    # Comma-separated wallet addresses the operator settles from (cataloging,
    # re-indexing, seed purchases). Lets the dashboard/ledger tell a real
    # external sale apart from the operator paying itself — revenue rows are
    # otherwise indistinguishable by amount or agent_id alone.
    operator_wallets: str = ""
    # Published in the OpenAPI document as info.contact.email. x402scan uses it
    # to verify origin ownership and shows it to buyers as the operator contact;
    # it is public and scrapeable by design, so keep it an address the operator
    # is happy to publish.
    contact_email: str = "kwizzlesurp10@gmail.com"
    # Comma-separated signatures proving the operator controls this origin.
    # x402scan reads these from OpenAPI `x-discovery.ownershipProofs` (preferred)
    # or the /.well-known/x402 fan-out, and upgrades a listing from "anyone can
    # submit a URL" to ownership-verified. Empty by default: producing one means
    # signing with the receive wallet's key, which only the operator can do —
    # never the assistant, and never from this box.
    ownership_proofs: str = ""
    swarm_target_ltv_cac: float = 3.0  # target revenue/cost ratio; also the min pricing multiple
    swarm_min_margin_ratio: float = 0.5  # floor on margin/price
    # Network the merchant lists composites on. Must be one the seller facilitator
    # supports (x402.org only settles `exact` on eip155:84532; mainnet selling
    # needs a mainnet-capable facilitator such as Coinbase CDP).
    swarm_sell_network: str = "eip155:84532"

    # Per-transaction Base fee decision (paid HTTP resource, x402-gated).
    # The cheap loop-resident tier beside the $0.05 full Pulse: measured demand
    # concentrates in calls a bot makes on every iteration, and $0.01 gives a
    # first-call entry point at the market's p25 price.
    tx_decision_price: str = "$0.01"

    # MN property compliance product (paid HTTP resource, x402-gated)
    mn_data_base_url: str = (
        "https://services.arcgis.com/afSMGVsC7QlRK1kZ/ArcGIS/rest/services"
    )
    mn_property_check_price: str = "$0.01"

    # US City Open-Data Compliance Network (app/city_compliance/) — multi-city
    # paid property/rental/violation endpoints under /us/{code}/property-check.
    # Includes Minneapolis (mn) as a network path; canonical MN product remains
    # /mn/property-check. Price shared across network cities unless overridden.
    city_network_price: str = "$0.01"

    # Multi-city rental diligence pack (POST /tasks/us-rental-diligence).
    # Access-barrier composite: reuses city open-data joins, priced above the
    # $0.01 single-address tier. Hard clamp [min, max] rejects misconfig at build.
    diligence_pack_price: str = "$1.50"
    diligence_pack_min_usdc: float = 0.75
    diligence_pack_max_usdc: float = 2.50
    diligence_pack_max_properties: int = 5

    # Middleware pilot (app/x402_middleware_pilot.py): a standalone route gated
    # via the x402 SDK's own FastAPI middleware (x402.http.middleware.fastapi)
    # instead of this repo's hand-rolled challenge/verify/settle path. Purely
    # additive — does not touch Pulse/tx-decision/mn-property-check. Priced
    # nominally since it exists to prove the integration, not to sell.
    middleware_pilot_price: str = "$0.001"

    # "Pay-as-you-go access" credit pack: small denomination so users don't
    # commit to large up-front sums. Each call costs one unit (~$0.01 on Base).
    # Front-end can display "x credits remaining" without exposing CAIP-2 or
    # wallet details; the server redeems credits into x402 settlement silently.
    access_credit_pack_price: str = "$0.05"
    access_credit_pack_size: int = 5

    # Base transaction finality check (app/finality_check.py) -- the first real
    # paid product gated via the middleware pilot rather than a hand-rolled
    # challenge/verify/settle path. Priced like /base/tx-decision: a cheap
    # loop-resident call, this time for after a tx is submitted rather than
    # before.
    finality_check_price: str = "$0.01"

    # Buyer payment-policy consistency inspector (POST /x402/policy-check, MCP, A2A).
    # Default disabled: enable only after operator review (hypothesis pricing).
    policy_check_enabled: bool = False
    policy_check_price: str = "$0.01"
    policy_check_max_header_bytes: int = 65536
    policy_check_max_decoded_bytes: int = 262_144
    policy_check_max_accepts: int = 16
    # When Redis is configured but unreachable, refuse paid idempotent delivery
    # instead of single-worker in-memory dedup.
    policy_check_idempotency_redis_strict: bool = True

    # MailRail communication & alert dispatch rail
    mailrail_enabled: bool = False
    mailrail_provider: str = "mock"  # "mock", "file", "smtp", "resend", "webhook", "agentmail"
    mailrail_api_key: str | None = None
    mailrail_from_address: str = "agents@x402.org"
    mailrail_admin_recipient: str | None = None
    # AgentMail inbox id (defaults to MAILRAIL_FROM_ADDRESS when unset).
    mailrail_inbox_id: str | None = None
    # Svix signing secret from the AgentMail webhook (whsec_...).
    mailrail_agentmail_webhook_secret: str | None = None
    mailrail_smtp_url: str | None = None
    mailrail_webhook_url: str | None = None
    # Extra postmaster ids, comma-separated. x402-mailrail-postmaster is always allowed.
    # GITHUB_TOKEN and GITHUB_REPO are host secrets for operator notify. Leave them
    # unset and MailRail does not open GitHub issues. Do not commit them.
    mailrail_allowed_agent_ids: str = ""
    github_token: str | None = None
    github_repo: str | None = None

    # Autonomous Cache Warmer & Pulse Auto-Freshness Engine
    cache_warmer_enabled: bool = True
    cache_warmer_interval_seconds: int = 60


settings = Settings()
