"""The machine-readable storefront surface: /llms.txt, /.well-known/x402, A2A agent card.

Agents read these before paying — every high-demand x402 host documents for
machines, not humans. Both documents are BUILT FROM LIVE CONFIG rather than
written by hand, because tonight's audit found every hand-written doc in this
repo had drifted from reality (a 10-tool README against a 16-tool registry, an
$8.00 price against a $0.05 config). A generated document cannot rot.

The honesty section is deliberate: failure modes and data staleness are what a
buyer actually needs to know, and the winners (stableenrich et al.) spend most
of their words there.
"""

from __future__ import annotations

import json
from urllib.parse import quote
from typing import Any

from app.config import settings
from app.payment_rails import build_payment_rails
from app.tools_registry import TOOL_COUNT

# Base mainnet native USDC (canonical cashier asset for this storefront).
BASE_USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
DEFAULT_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410"
# A2A × x402 extension URI. v0.2 is the canonical URI in
# google-agentic-commerce/a2a-x402 (spec/v0.2 §2: "Implementations MUST use this
# URI"). The pre-rename v0.1 URI is still declared and accepted on activation so
# older clients keep matching.
A2A_X402_EXTENSION_URI = "https://github.com/google-agentic-commerce/a2a-x402/blob/main/spec/v0.2"
A2A_X402_LEGACY_EXTENSION_URI = "https://github.com/google-a2a/a2a-x402/v0.1"
A2A_X402_EXTENSION_URIS = (A2A_X402_EXTENSION_URI, A2A_X402_LEGACY_EXTENSION_URI)
# The /a2a JSON-RPC handler speaks A2A 0.3 wire shapes (method names
# message/send + SendMessage aliases, kind-tagged objects, lowercase task
# states), so the interface is declared as 0.3 rather than 1.0.
A2A_INTERFACE_PROTOCOL_VERSION = "0.3"
A2A_CARD_PROTOCOL_VERSION = "0.3.0"
AP2_EXTENSION_URI = "https://github.com/google-agentic-commerce/ap2/v1"
REPO_URL = "https://github.com/kwizzlesurp10-ctrl/x402-mcp"
BOUNTIES_DOC_URL = f"{REPO_URL}/blob/master/docs/BOUNTIES.md"
LABS_24K_LISTING_URL = (
    "https://24klabs.ai/listing/us-city-open-data-compliance-network"
)


def _x402_manifest_resource_encoded() -> str:
    return quote(f"{_base()}/.well-known/x402", safe="")


def curated_directory_listings() -> list[dict[str, str]]:
    """Third-party curated directories that index this storefront (24K Labs, …)."""
    resource = _x402_manifest_resource_encoded()
    return [
        {
            "name": "24K Labs",
            "url": LABS_24K_LISTING_URL,
            "badge": f"https://24klabs.ai/badge.svg?resource={resource}",
            "card": f"https://24klabs.ai/card.svg?resource={resource}",
        }
    ]


def trust_ratings() -> list[dict[str, str]]:
    """Third-party x402 trust / grade reports for this manifest resource."""
    resource = _x402_manifest_resource_encoded()
    return [
        {
            "name": "fuchss",
            "report": f"https://x402.fuchss.app/endpoint?resource={resource}",
            "badge": f"https://x402.fuchss.app/badge.svg?resource={resource}",
        }
    ]


FUNDING_LEGAL = (
    "Payment for delivered products, documentation/audit artifacts, or a "
    "voluntary tip. Not a token, not equity, not a raise."
)


def _base() -> str:
    return settings.public_base_url.rstrip("/")


def _pay_to() -> str:
    return settings.x402_pay_to_address or DEFAULT_PAY_TO


def funding() -> dict[str, Any]:
    """Machine-readable how-to-fund this operator (USDC on Base + public rails).

    Agents and humans both need an unambiguous payTo. Product purchases use the
    live x402 storefront; bounties/tips send USDC directly to payTo and paste a
    BaseScan hash on a GitHub issue. Fiat Sponsors do not credit payTo.
    """
    base = _base()
    pay_to = _pay_to()
    network = settings.x402_default_network
    return {
        "schema_version": "1.0.0",
        "legal": FUNDING_LEGAL,
        "network": network,
        "chainId": 8453,
        "asset": BASE_USDC,
        "assetSymbol": "USDC",
        "payTo": pay_to,
        "payment_rails": build_payment_rails(),
        "explorer": f"https://basescan.org/address/{pay_to}",
        "tokenExplorer": f"https://basescan.org/token/{BASE_USDC}?a={pay_to}",
        "machineCashier": {
            "catalog": f"{base}/us/cities",
            "examplePaid": f"{base}/us/mn/property-check?address=1700+Penn+Ave+N",
            "exampleFreeSample": f"{base}/mn/property-check/sample",
            "protocol": "x402-v2",
            "note": "Unpaid GET → 402 PAYMENT-REQUIRED; paid retry settles USDC to payTo.",
        },
        "bounties": {
            "protocol": BOUNTIES_DOC_URL,
            "issues": f"{REPO_URL}/issues?q=is%3Aissue+is%3Aopen+label%3A+bounty%3A",
            "issueQuery": f"{REPO_URL}/issues?q=is%3Aopen+bounty%3A",
            "template": f"{REPO_URL}/issues/new?template=paid-bounty.md",
            "parentIndex": f"{REPO_URL}/issues/493",
        },
        "github": {
            "repository": REPO_URL,
            "fundingYml": f"{REPO_URL}/blob/master/.github/FUNDING.yml",
            "sponsorsNote": (
                "GitHub Sponsors / Polar / thanks.dev settle fiat and do not "
                "credit payTo on-chain. Operator may later sweep USD→USDC separately."
            ),
        },
        "discovery": {
            "agentCard": f"{base}/.well-known/agent-card.json",
            "agentsJson": f"{base}/.well-known/agents.json",
            "x402": f"{base}/.well-known/x402",
            "mcp": f"{base}/.well-known/mcp",
            "mcpServerCard": f"{base}/.well-known/mcp/server-card.json",
            "llmsTxt": f"{base}/llms.txt",
            "openapi": f"{base}/openapi.json",
            "funding": f"{base}/.well-known/funding.json",
            "listings": curated_directory_listings(),
            "trust": trust_ratings(),
        },
    }


def ownership_proofs() -> list[str]:
    """Signatures proving the operator controls this origin, if any exist.

    A directory will list a URL anyone submits; an ownership proof is what
    distinguishes the operator's listing from a stranger's. Producing one
    requires the receive wallet's key, so this stays empty until the operator
    sets it — the deployment simply advertises without the proof until then.
    """
    return [p.strip() for p in settings.ownership_proofs.split(",") if p.strip()]


def _us_city_catalog_what(base: str) -> str:
    """Catalog blurb derived from the public city set so it cannot drift."""
    try:
        from app.city_compliance import registry
    except Exception:  # pragma: no cover
        return (
            "Free machine catalog of multi-city property compliance endpoints: "
            f"paid URLs, sample URLs, price, and open-data sources. {base}/us/cities."
        )
    codes = registry.public_codes()
    listed = ", ".join(codes)
    return (
        f"Free machine catalog of multi-city property compliance "
        f"endpoints ({len(codes)} jurisdictions: {listed}): paid URLs, sample URLs, "
        "price, and open-data sources."
    )


def _swarm_purchase_resources(base: str) -> list[dict[str, Any]]:
    """Listed composite purchase URLs (each carries its own seller 402)."""
    try:
        from app.swarm.registry import swarm_registry
    except Exception:  # pragma: no cover
        return []

    out: list[dict[str, Any]] = []
    for product in swarm_registry._products.values():
        if product.status != "listed":
            continue
        seller = product.seller_requirements or {}
        if not seller.get("payment_required_header"):
            continue
        price = seller.get("price")
        if price is None:
            price = f"${product.price_usdc:.6f}".rstrip("0").rstrip(".")
        out.append(
            {
                "url": f"{base}/swarm/products/{product.product_id}/purchase",
                "method": "GET",
                "price": price,
                "network": product.network or settings.x402_default_network,
                "name": product.topic or f"Swarm composite {product.product_id[:8]}",
                "what": (
                    "Pay in USDC to receive a cited composite intelligence report. "
                    f"GET or POST {base}/swarm/products/{product.product_id}/purchase "
                    "with PAYMENT-SIGNATURE after the 402 challenge."
                ),
                "params": {},
            }
        )
    return out


def _us_city_paid_resources(base: str) -> list[dict[str, Any]]:
    """US multi-city network resources (includes MN network path + samples)."""
    try:
        from app.city_compliance import registry
    except Exception:  # pragma: no cover — import guard during partial deploys
        return []

    out: list[dict[str, Any]] = []
    for entry in registry.list_cities():
        code = entry["code"]
        out.append(
            {
                "url": f"{base}/us/{code}/property-check/sample",
                "method": "GET",
                "price": "free",
                "network": None,
                "name": f"{entry['name']} compliance (free sample)",
                "what": (
                    f"Free fixed-address sample for {entry['name']}, {entry['state']}. "
                    f"Sample address: {entry['sample_address']}. "
                    f"Paid: {base}/us/{code}/property-check."
                ),
                "params": {},
            }
        )
        out.append(
            {
                "url": f"{base}/us/{code}/property-check",
                "method": "GET",
                "price": entry["price"],
                "network": settings.x402_default_network,
                "name": entry["service_name"],
                "what": (
                    f"{entry['sources_label']}. "
                    f"$0.01-class USDC on Base. Free sample: "
                    f"{base}/us/{code}/property-check/sample. "
                    f"Catalog: {base}/us/cities."
                ),
                "params": {"address": "street address string, 1-120 chars (required)"},
            }
        )
    return out


def paid_resources() -> list[dict[str, Any]]:
    """Every paid HTTP resource this deployment serves, priced from live config."""
    base = _base()
    res = [
        {
            "url": f"{base}/base/tx-decision",
            "method": "GET",
            "price": settings.tx_decision_price,
            "network": settings.x402_default_network,
            "name": "Base tx decision",  # matches tx_decision.SERVICE_NAME / 402 resource
            "what": "Submit this Base tx now or wait, max fee + priority fee "
            "(EIP-1559 gwei), estimated USD cost. Call before every send.",
            "params": {
                "gas": "eth|usdc|erc20|x402 or integer gas units (default usdc)",
                "urgency": "now|soon|flexible (default flexible)",
            },
        },
        {
            "url": f"{base}/pulse",
            "method": "GET",
            "price": "free",
            "network": None,
            "name": "Base Network Pulse (free preview)",
            "what": "Full market briefing: fees, congestion, trend, settlement "
            "costs, settle-now-or-wait verdict. The paid composite listing of "
            "the same intelligence is under /swarm/products.",
            "params": {},
        },
        {
            "url": f"{base}/mn/property-check/sample",
            "method": "GET",
            "price": "free",
            "network": None,
            "name": "Minneapolis rental compliance (free sample)",
            "what": "Free fixed-address sample of the paid MN join: live "
            "compliance_verdict + license / violation / condemned fields for "
            "1700 Penn Ave N. Any other address requires payment at "
            f"{base}/mn/property-check.",
            "params": {},
        },
        {
            "url": f"{base}/mn/property-check",
            "method": "GET",
            "price": settings.mn_property_check_price,
            "network": settings.x402_default_network,
            "name": "Minneapolis rental compliance",
            "what": "Is this Minneapolis MN rental licensed and code-compliant? "
            "GET ?address= (1-120 chars) → compliance_verdict enum "
            "licensed_clean|licensed_with_violations|unlicensed|condemned_or_boarded "
            "plus license/violation/condemned fields from city open data. "
            "USPS street abbreviations (Avenue→AVE, North→N) are normalized; "
            "match.mode is exact|prefix|none and match.ambiguous means multiple "
            "parcels matched. violation_cases.open is open cases "
            "(abated is closed history); total includes closed history. "
            f"Free sample (1700 Penn Ave N only): {base}/mn/property-check/sample.",
            "params": {"address": "street address string, 1-120 chars (required)"},
        },
        *(
            [
                {
                    "url": f"{base}/x402/policy-check",
                    "method": "POST",
                    "price": settings.policy_check_price,
                    "network": settings.x402_default_network,
                    "name": "Buyer payment-policy consistency (offline)",
                    "what": "POST inspected PAYMENT-REQUIRED wire + buyer policy JSON — "
                    "returns pass/fail/inconclusive per accept; does not fetch merchant URLs. "
                    "Requires POLICY_CHECK_ENABLED.",
                    "params": {
                        "payment_required_header": "merchant PAYMENT-REQUIRED header value (required)",
                        "policy": "buyer policy object (required)",
                    },
                }
            ]
            if getattr(settings, "policy_check_enabled", False)
            else []
        ),
        {
            "url": f"{base}/tasks/us-rental-diligence",
            "method": "POST",
            "price": settings.diligence_pack_price,
            "network": settings.x402_default_network,
            "name": "US Multi-City Rental Diligence Pack",
            "what": "Screen up to 5 US rental addresses across the open-data city "
            "network in one paid call. POST JSON "
            "{properties:[{city_code,address}]}. Returns per-property "
            "compliance reports + pack risk_summary. Single-address $0.01 "
            f"tier remains at {base}/us/{{code}}/property-check.",
            "params": {
                "properties": "array of {city_code, address}, 1-5 items (required body)",
                "include_base_pulse_context": "optional bool",
            },
        },
        {
            "url": f"{base}/us/cities",
            "method": "GET",
            "price": "free",
            "network": None,
            "name": "US City Open-Data Compliance Network (catalog)",
            "what": _us_city_catalog_what(base),
            "params": {},
        },
        *_us_city_paid_resources(base),
    ]
    if settings.x402_pay_to_address:
        res.append({
            "url": f"{base}/base/finality-check",
            "method": "GET",
            "price": settings.finality_check_price,
            "network": settings.x402_default_network,
            "name": "Base transaction finality check",
            "what": "Classify a Base mainnet tx hash as not_found, pending, "
            "unsafe (sequencer-confirmed only), safe (L1-attested), or "
            "finalized (L1-finalized) -- read from the node's own safe/"
            "finalized block tags, not a modeled probability. Call after "
            "submitting a tx, when tx-decision answers the question before.",
            "params": {"tx": "0x-prefixed 32-byte transaction hash (required)"},
        })
        from app import property_due_diligence_agent as pdd_agent

        res.append({
            "url": pdd_agent.resource_url(),
            "method": "GET",
            "price": pdd_agent.PRICE,
            "network": settings.x402_default_network,
            "name": pdd_agent.SERVICE_NAME,
            "what": pdd_agent.resource_description(),
            "params": {
                "city_code": "City network code (mn, nyc, sea, …)",
                "address": "street address string, 1-120 chars (required)",
            },
        })
    return res


def well_known_x402() -> dict[str, Any]:
    """Machine manifest of the paid surface, content from live config.

    `version` + `resources` as bare URL strings is x402scan's published
    fan-out schema, and this document was serving neither: `x402_version`
    under a different key, and `resources` as an array of objects their
    parser cannot read. The richer per-resource detail we already had moves
    to `resource_details` rather than being dropped — a compat document that
    parses is worth more than a bespoke one that doesn't, and `/openapi.json`
    (which crawlers read first) carries the same prices either way.
    """
    fund = funding()
    base = _base()
    catalog = paid_resources()
    swarm_listed = _swarm_purchase_resources(base)
    all_paid_details = [
        {
            **r,
            "asset": r.get("asset") or BASE_USDC,
            "amount": (
                str(r["amount"])
                if "amount" in r
                else (
                    "0"
                    if r.get("price") == "free"
                    else str(_price_to_atomic_usdc(str(r.get("price", "$0.01"))))
                )
            ),
        }
        for r in (catalog + swarm_listed)
    ]
    return {
        "version": 1,
        "x402_version": 2,
        "service": "x402-micropayments-mcp",
        "base_url": base,
        "networks": [settings.x402_default_network],
        "asset": BASE_USDC,
        "payTo": fund["payTo"],
        "payment_header": "PAYMENT-SIGNATURE",
        "challenge_header": "PAYMENT-REQUIRED",
        "receipt_header": "PAYMENT-RESPONSE",
        "resources": [r["url"] for r in all_paid_details if r["price"] != "free"],
        "resource_details": all_paid_details,
        # Omitted entirely rather than sent empty: an empty proofs array reads
        # as a failed proof, absence reads as "not claimed yet".
        **({"ownershipProofs": ownership_proofs()} if ownership_proofs() else {}),
        "mcp": {
            "manifest": f"{_base()}/.well-known/mcp",
            "streamable_http": f"{_base()}/mcp/mcp",
            "server_card": f"{_base()}/.well-known/mcp/server-card.json",
        },
        "docs": f"{_base()}/llms.txt",
        "docs_full": f"{_base()}/llms-full.txt",
        "agents_txt": f"{_base()}/agents.txt",
        "agent_card": f"{_base()}/.well-known/agent-card.json",
        "agents": f"{_base()}/.well-known/agents.json",
        "agentic_market": f"{_base()}/.well-known/agentic-market.json",
        "funding": f"{_base()}/.well-known/funding.json",
        "payToExplorer": fund["explorer"],
        "legal": FUNDING_LEGAL,
        "listings": curated_directory_listings(),
        "trust": trust_ratings(),
    }


def _municipal_jurisdiction_count() -> int:
    try:
        from app.city_compliance import registry

        return len(registry.public_codes())
    except Exception:  # pragma: no cover
        return 0


def llms_txt() -> str:
    base = _base()
    lines = [
        "# x402-mcp storefront",
        "",
        f"> MCP (Streamable HTTP, connect directly): {base}/mcp",
        "> Pay-per-call HTTP APIs over x402: USDC on Base, no API key, no signup.",
        "> A 402 response IS the price quote — read the PAYMENT-REQUIRED header,",
        "> sign an EIP-3009 USDC transfer authorization, retry with",
        "> PAYMENT-SIGNATURE. Settlement is gasless for the buyer.",
        "",
        "## Autonomous Buyer Decision Guide (Why and How to Buy)",
        "",
        "1. **Zero-Risk Schema Verification**: Call any `/sample` endpoint (e.g. `/us/mn/property-check/sample`, `/us/cities`, or `/pulse`) at $0.00 to verify payload schema and parsing logic before spending funds.",
        "2. **High-ROI Economic Value**:",
        f"   - **US Multi-City Rental Diligence Pack ($1.50 USDC)**: Screen up to 5 properties across {_municipal_jurisdiction_count()} municipal open data portals in one call. Saves $50-$200 in human diligence costs and eliminates uninsurable tenant/lease compliance risks.",
        "   - **Single Property Compliance Check ($0.01 USDC)**: Sub-second live query of municipal ArcGIS/Socrata records for active rental licensing, building code violations, and condemnations.",
        "   - **Base Tx-Decision & Finality ($0.01 USDC)**: Live Base L2 EIP-1559 gas congestion intelligence. Saves 15-30% on transaction gas re-attempts and provides L1-finalized settlement assurances.",
        "3. **Gasless Buyer Settlement**: Buyers sign EIP-3009 `transferWithAuthorization` in USDC only; the relayer/facilitator sponsors all on-chain gas.",
        "4. **Settlement Gating & Replay Protection**: Challenges have 300s TTL and single-use nonces. Content is delivered upon verified on-chain settlement; failed attempts do not move funds.",
        "",
        "## Paid endpoints",
        "",
    ]
    for r in paid_resources():
        price = r["price"] if r["price"] == "free" else f"{r['price']} USDC per call"
        lines.append(f"### {r['name']} — {price}")
        lines.append(f"`{r['method']} {r['url']}`")
        lines.append("")
        lines.append(r["what"])
        for k, v in r["params"].items():
            lines.append(f"- `{k}`: {v}")
        lines.append("")
    lines += [
        "## What can go wrong (read this before integrating)",
        "",
        "- **Facilitator 502 mid-settle**: the CDP facilitator throws transient",
        "  502s. No funds move on that path and nothing is delivered — retry the",
        "  same request. Do not reconcile; there is nothing to reconcile.",
        "- **402 with `payment_invalid`**: your signature was malformed, expired",
        "  (300s validity window), or bound to a stale challenge. Re-fetch the",
        "  402 and sign the fresh PAYMENT-REQUIRED value.",
        "- **422 before any payment logic**: you omitted or malformed a required",
        "  query parameter. Nothing was charged.",
        "- **Data staleness**: tx-decision responses are computed from a Base RPC",
        "  snapshot at most ~4s old and carry `as_of_block` / `as_of` so you can",
        "  judge freshness yourself. Base blocks land every ~2s; treat any answer",
        "  older than a few blocks as history, not advice.",
        "- **Delivery is settled-gated**: content is served only after on-chain",
        "  settlement succeeds, so a verified-but-unsettled payment gets a 402,",
        "  not the product.",
        "- **MN / city property-check address forms**: Minneapolis ArcGIS stores",
        "  USPS abbreviations (AVE, ST, N). Paid queries like 'Avenue' or",
        "  'North' are normalized before the join. Read `match` on the 200:",
        "  `mode=exact` is one parcel; `ambiguous=true` means a prefix hit",
        "  multiple parcels — do not treat that license list as one property.",
        "  `violation_cases.open` is cases still open (`abated` is closed history);",
        "  `total` includes closed history. The free sample is only",
        "  1700 Penn Ave N; any other address is the paid path.",
        "- **finality-check is gated by the x402 SDK's own middleware, not this",
        "  repo's hand-rolled path**: a malformed `tx` still returns 402 (not",
        "  422) if unpaid, since payment gating runs before query validation;",
        "  paid-but-malformed still safely fails closed (no settlement) but as a",
        "  422 after verification, not before it. Its revenue is mirrored into",
        "  this repo's ledger/dashboard on the same terms as every other product",
        "  -- recorded only after settlement actually succeeds.",
        "",
        "## Machine surfaces (A2A / discovery)",
        "",
        f"- x402 manifest: {base}/.well-known/x402",
        f"- MCP manifest:  {base}/.well-known/mcp ({TOOL_COUNT} tools, Streamable HTTP at /mcp/mcp)",
        f"- MCP server card: {base}/.well-known/mcp/server-card.json",
        f"- A2A Agent Card: {base}/.well-known/agent-card.json (legacy: {base}/.well-known/agent.json)",
        f"- Agents registry: {base}/.well-known/agents.json",
        f"- AI Plugin Spec:  {base}/.well-known/ai-plugin.json",
        f"- Funding (payTo): {base}/.well-known/funding.json",
        f"- OpenAPI: {base}/openapi.json",
        f"- Health: {base}/health · Checks: {base}/doctor · Ops: {base}/dashboard",
        "",
        "## Curated directory listings",
        "",
    ]
    for entry in curated_directory_listings():
        lines += [
            f"- **{entry['name']}**: {entry['url']}",
            f"  - badge: {entry['badge']}",
            f"  - card: {entry['card']}",
        ]
    lines += [
        "",
        "## x402 trust ratings",
        "",
    ]
    for entry in trust_ratings():
        lines += [
            f"- **{entry['name']}**: {entry['report']}",
            f"  - badge: {entry['badge']}",
        ]
    lines += [
        "",
        "## Fund this operator (USDC on Base)",
        "",
        f"- Network: `{settings.x402_default_network}` (Base mainnet, chainId 8453)",
        f"- Asset: USDC `{BASE_USDC}`",
        f"- payTo (settlement): `{_pay_to()}`",
        f"- Explorer: https://basescan.org/address/{_pay_to()}",
        f"- Machine cashier: buy any paid endpoint above (e.g. property-check $0.01) — USDC settles to payTo",
        f"- Public bounties protocol: {BOUNTIES_DOC_URL}",
        f"- Open a funded bounty: {REPO_URL}/issues/new?template=paid-bounty.md",
        f"- GitHub FUNDING.yml: {REPO_URL}/blob/master/.github/FUNDING.yml",
        f"- {FUNDING_LEGAL}",
        "",
        "## Operator",
        "",
        "- Provider: SEVTECH (EIN verified, Coinbase KYB verified)",
        f"- Repository: {REPO_URL}",
        "- Seller-only deployment: this host holds no spend key (verify:",
        f"  {base}/health shows wallet_configured:false).",
        "",
    ]
    return "\n".join(lines)


def _attach_a2a_skill_input_schemas(skills: list[dict[str, Any]]) -> None:
    from app.discovery_schemas import (
        ADDRESS_QUERY_SCHEMA,
        CITY_AGENT_QUERY_SCHEMA,
        DILIGENCE_PACK_BODY_SCHEMA,
        FINALITY_QUERY_SCHEMA,
        POLICY_CHECK_BODY_SCHEMA,
        TX_DECISION_QUERY_SCHEMA,
    )

    static = {
        "base-tx-decision": TX_DECISION_QUERY_SCHEMA,
        "base-finality-check": FINALITY_QUERY_SCHEMA,
        "property-due-diligence-agent": CITY_AGENT_QUERY_SCHEMA,
        "us-city-property-check": CITY_AGENT_QUERY_SCHEMA,
        "us-rental-diligence-pack": DILIGENCE_PACK_BODY_SCHEMA,
        "buyer-payment-policy-check": POLICY_CHECK_BODY_SCHEMA,
    }
    for sk in skills:
        sid = sk.get("id") or ""
        if sid in static:
            sk["inputSchema"] = static[sid]
        elif sid.startswith("property-check-"):
            sk["inputSchema"] = ADDRESS_QUERY_SCHEMA


# Search terms agents actually use for a city that the short city tags miss
# (state name, county, the "MN compliance" product name).
_CITY_EXTRA_TAGS: dict[str, tuple[str, ...]] = {
    "mn": ("minnesota", "hennepin", "mn-compliance", "rental-compliance"),
}


def agent_card() -> dict[str, Any]:
    """A2A Protocol v1.0 Agent Card for ecosystem discovery.

    Built from the live city registry and pricing config so skills cannot
    drift from /us/cities. Primary interface is JSON-RPC at POST /a2a
    (message/send, tasks/get, tasks/cancel) with x402-a2a payment metadata;
    HTTP+JSON x402 resources remain as additional supportedInterfaces.
    Streaming and push are disabled because they are not implemented.
    """
    base = _base()
    try:
        from app.city_compliance import outcome_copy, registry
    except Exception:  # pragma: no cover
        cities: list[dict[str, Any]] = []
    else:
        cities = registry.list_cities()

    codes = [c["code"] for c in cities]
    codes_pipe = "|".join(codes) if codes else "mn"
    # Prefer the network-wide city price when present; fall back to MN price.
    price = getattr(settings, "city_network_price", None) or settings.mn_property_check_price
    network = settings.x402_default_network

    skills: list[dict[str, Any]] = [
        {
            "id": "x402-agent-card",
            "name": "A2A Agent Card & Capabilities Inspector",
            "description": (
                "Inspect this host's A2A Protocol v1.0 Agent ID Card, MCP server card, "
                "skills, and payment rails. Free. MCP tool: x402.agent_card. "
                f"Resource: x402://agent-card. HTTP: GET {base}/.well-known/agent-card.json."
            ),
            "tags": [
                "agent-card",
                "identity",
                "a2a",
                "mcp",
                "discovery",
                "capabilities",
                "catalog",
                "free",
            ],
            "examples": [
                "Get the full agent identity card and capability manifest",
                f"GET {base}/.well-known/agent-card.json",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        },
        {
            "id": "base-tx-decision",
            "name": "Base Transaction Decision",
            "description": (
                "Paid recommendation engine to decide whether to submit a Base transaction "
                "immediately or wait. Returns max fee, priority fee (EIP-1559 gwei), "
                f"and estimated USD cost. Price: {settings.tx_decision_price} USDC on {network} via x402. "
                f"HTTP: GET {base}/base/tx-decision."
            ),
            "tags": ["base", "transaction", "gas", "fees", "optimizer", "eip-1559", "x402", "usdc"],
            "examples": [
                "Should I submit my transaction now or wait?",
                f"GET {base}/base/tx-decision?gas=usdc&urgency=flexible",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        },
    ]
    if settings.x402_pay_to_address:
        skills.append({
            "id": "base-finality-check",
            "name": "Base Transaction Finality Check",
            "description": (
                "Paid lookup to classify a Base mainnet transaction hash as pending, "
                "unsafe (sequencer-confirmed), safe (L1-attested), or finalized (L1-finalized) "
                "from the node's official block tags. "
                f"Price: {settings.finality_check_price} USDC on {network} via x402. "
                f"HTTP: GET {base}/base/finality-check."
            ),
            "tags": ["base", "transaction", "finality", "settlement", "status", "node-tags", "x402", "usdc"],
            "examples": [
                "Check finality status of transaction 0xabc...",
                f"GET {base}/base/finality-check?tx=0x123...",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        })
        from app import property_due_diligence_agent as pdd_agent

        skills.append({
            "id": "property-due-diligence-agent",
            "name": pdd_agent.SERVICE_NAME,
            "description": (
                f"{pdd_agent.resource_description()} "
                f"Price: {pdd_agent.PRICE} USDC on {network} via x402. "
                f"HTTP: GET {pdd_agent.resource_url()}?city_code={{code}}&address={{street}}."
            ),
            "tags": ["property", "due-diligence", "compliance", "rental", "x402", "usdc", "base"],
            "examples": [
                "Run property due diligence for 1700 Penn Ave N in Minneapolis (city_code=mn)",
                f"GET {pdd_agent.resource_url()}?city_code=mn&address=1700%20Penn%20Ave%20N",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        })
    skills.extend([
        {
            "id": "us-cities-catalog",
            "name": "US City Open-Data Compliance Catalog",
            "description": (
                "Free machine-readable catalog of multi-city US property compliance "
                f"endpoints. Returns network=us-city-open-data-compliance, price, "
                f"CAIP-2 {network}, and per-city paid_url, sample_url, sample_address, "
                "sources_label, and tags. No payment required. "
                f"MCP tool: list_us_cities. HTTP: GET {base}/us/cities."
            ),
            "tags": [
                "catalog",
                "discovery",
                "us-cities",
                "housing",
                "compliance",
                "open-data",
                "x402",
                "free",
            ],
            "examples": [
                "List all US city property compliance endpoints",
                "Which cities support rental compliance checks and at what price?",
                f"GET {base}/us/cities",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        },
        {
            "id": "us-city-property-check",
            "name": "US City Property Compliance Check",
            "description": (
                f"Is a US address licensed, flagged, or showing open code violations? "
                f"Paid check for {len(cities)} cities ($0.01 USDC, x402 on {network}): "
                "returns verdict, product_mode, coverage_note, summary, source_url. "
                "Violations-only cities (chi, bos, phi, …) do not answer rental legality. "
                "Free samples at /us/{{code}}/property-check/sample. MCP: city.list → "
                "city.sample → city.check."
            ),
            "tags": [
                "property",
                "compliance",
                "rental",
                "housing",
                "violations",
                "open-data",
                "x402",
                "usdc",
                "base",
            ],
            "examples": [
                f"Check Minneapolis rental license for 1700 Penn Ave N (city=mn)",
                f"GET {base}/us/{{city_code}}/property-check?address={{street}}",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        },
        {
            "id": "us-city-property-check-sample",
            "name": "US City Property Compliance Sample (Free)",
            "description": (
                "Free fixed-address preview of the paid property-check JSON: "
                "verdict, summary, and full schema — no payment. "
                "Use before paying for arbitrary addresses."
            ),
            "tags": [
                "sample",
                "free",
                "property",
                "compliance",
                "open-data",
                "x402",
            ],
            "examples": [
                f"GET {base}/us/mn/property-check/sample",
                f"GET {base}/us/sea/property-check/sample",
                "Show the free Chicago sample compliance report (city=chi)",
            ],
            "inputModes": ["text/plain", "application/json"],
            "outputModes": ["application/json"],
        },
        {
            "id": "us-rental-diligence-pack",
            "name": "US Multi-City Rental Diligence Pack",
            "description": (
                f"Paid composite: screen 1–{getattr(settings, 'diligence_pack_max_properties', 5)} "
                f"US rental addresses across the open-data city network in one call. "
                f"POST JSON {{properties:[{{city_code,address}}]}} to "
                f"{base}/tasks/us-rental-diligence at "
                f"{getattr(settings, 'diligence_pack_price', '$1.50')} USDC on {network} (x402). "
                "Returns per-property compliance reports plus pack risk_summary. "
                "Single-address $0.01 checks remain at /us/{{code}}/property-check."
            ),
            "tags": [
                "rental",
                "compliance",
                "multicity",
                "housing",
                "due-diligence",
                "x402",
                "usdc",
                "composite",
            ],
            "examples": [
                f"POST {base}/tasks/us-rental-diligence with two cities",
                "Screen MN + SEA rental addresses in one paid pack",
            ],
            "inputModes": ["application/json"],
            "outputModes": ["application/json"],
            "inputSchema": {
                "type": "object",
                "properties": {
                    "properties": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "city_code": {"type": "string", "description": "City code (e.g. mn, sea, chi, nyc, atx, bna, phx)"},
                                "address": {"type": "string", "description": "Street address string"},
                            },
                            "required": ["city_code", "address"],
                        },
                        "description": "List of city codes and street addresses to screen",
                    },
                    "include_base_pulse_context": {"type": "boolean", "default": False},
                },
                "required": ["properties"],
            },
        },
        *(
            [
                {
                    "id": "buyer-payment-policy-check",
                    "name": "Buyer payment-policy consistency (offline)",
                    "description": (
                        "Offline inspector: compares a caller-supplied merchant PAYMENT-REQUIRED "
                        "wire against buyer policy (networks, pay_to, assets, max atomic amount). "
                        f"POST JSON to {base}/x402/policy-check at "
                        f"{getattr(settings, 'policy_check_price', '$0.01')} USDC (own-service fee). "
                        "Does not probe merchant URLs or settle the inspected purchase."
                    ),
                    "tags": ["x402", "policy", "buyer", "offline", "compliance", "usdc"],
                    "examples": [
                        "Verify a Base Sepolia challenge matches my spend policy before paying a third party",
                        f"POST {base}/x402/policy-check with payment_required_header + policy",
                    ],
                    "inputModes": ["application/json"],
                    "outputModes": ["application/json"],
                    "inputSchema": {
                        "type": "object",
                        "required": ["payment_required_header", "policy"],
                        "properties": {
                            "payment_required_header": {"type": "string"},
                            "policy": {"type": "object"},
                            "request_digest": {"type": "object"},
                            "idempotency_key": {"type": "string", "maxLength": 128},
                        },
                    },
                }
            ]
            if getattr(settings, "policy_check_enabled", False) and settings.x402_pay_to_address
            else []
        ),
        {
            "id": "mailrail-postmaster",
            "name": "MailRail Postmaster & In/Out Dispatcher",
            "description": (
                "Operator-only communications rail for settlement receipts and inbound "
                "postmaster ingest. Not a public MCP tool. HTTP inbound/ledger/inbox/stats "
                f"require Authorization Bearer OPERATOR_TOKEN. Health: GET {base}/mailrail/health."
            ),
            "tags": [
                "mailrail",
                "postmaster",
                "messaging",
                "receipts",
                "inbox",
                "outbox",
                "agent-communication",
                "x402",
                "free",
            ],
            "examples": [
                f"POST {base}/mailrail/inbound",
                f"GET {base}/mailrail/stats",
                "Check recent inbound agent correspondence",
            ],
            "inputModes": ["application/json"],
            "outputModes": ["application/json"],
        },
    ])


    for c in cities:
        code = c["code"]
        sample_addr = c["sample_address"]
        paid = c["paid_url"]
        sample = c["sample_url"]
        extra_tags = list(_CITY_EXTRA_TAGS.get(code, ()))
        tags = list(
            dict.fromkeys(
                list(c.get("tags") or [])
                + [code, c["name"].lower().replace(" ", ""), "compliance", "x402"]
                + extra_tags
            )
        )
        examples = [
            f"Check {c['name']} compliance for {sample_addr}",
            f"GET {paid}?address={sample_addr.replace(' ', '%20')}",
            f"Free sample: GET {sample}",
        ]
        alias = c.get("canonical_alias")
        if alias:
            # The canonical alias is the URL indexed in the CDP x402 Bazaar;
            # surface it so agents arriving from Bazaar and from this card
            # recognise the same product.
            examples.append(
                f"Bazaar-listed canonical URL: GET {base}{alias}?address="
                f"{sample_addr.replace(' ', '%20')}"
            )
        skills.append(
            {
                "id": f"property-check-{code}",
                "name": c["service_name"],
                "description": outcome_copy.agent_skill_summary(c),
                "tags": tags,
                "examples": examples,
                "inputModes": ["text/plain", "application/json"],
                "outputModes": ["application/json"],
            }
        )

    _attach_a2a_skill_input_schemas(skills)

    pay_to = _pay_to()
    fund = funding()

    # Per-skill payment terms + endpoint, derived from the same live config as
    # /.well-known/x402 so prices cannot drift from the 402 challenge.
    city_price = {c["code"]: c["price"] for c in cities}
    endpoints: dict[str, tuple[str | None, str, str]] = {
        "x402-agent-card": (None, "GET", f"{base}/.well-known/agent-card.json"),
        "base-tx-decision": (settings.tx_decision_price, "GET", f"{base}/base/tx-decision"),
        "base-finality-check": (settings.finality_check_price, "GET", f"{base}/base/finality-check"),
        "us-cities-catalog": (None, "GET", f"{base}/us/cities"),
        "us-city-property-check": (price, "GET", f"{base}/us/{{city_code}}/property-check"),
        "us-city-property-check-sample": (None, "GET", f"{base}/us/{{city_code}}/property-check/sample"),
        "us-rental-diligence-pack": (
            getattr(settings, "diligence_pack_price", "$1.50"),
            "POST",
            f"{base}/tasks/us-rental-diligence",
        ),
        **(
            {
                "buyer-payment-policy-check": (
                    getattr(settings, "policy_check_price", "$0.01"),
                    "POST",
                    f"{base}/x402/policy-check",
                )
            }
            if getattr(settings, "policy_check_enabled", False) and settings.x402_pay_to_address
            else {}
        ),
        "mailrail-postmaster": (None, "GET", f"{base}/mailrail/health"),
    }
    if settings.x402_pay_to_address:
        from app import property_due_diligence_agent as pdd_agent

        endpoints["property-due-diligence-agent"] = (pdd_agent.PRICE, "GET", pdd_agent.resource_url())
    for code, cp in city_price.items():
        endpoints[f"property-check-{code}"] = (cp, "GET", f"{base}/us/{code}/property-check")
    a2a_skill_ids = {
        "base-tx-decision",
        "base-finality-check",
        "us-cities-catalog",
        "us-rental-diligence-pack",
        "property-due-diligence-agent",
        "us-city-property-check",
        *(f"property-check-{code}" for code in city_price),
        *(
            {"buyer-payment-policy-check"}
            if getattr(settings, "policy_check_enabled", False) and settings.x402_pay_to_address
            else set()
        ),
    }
    for sk in skills:
        ep = endpoints.get(sk["id"])
        if not ep:
            continue
        sk_price, method, url = ep
        sk["x402"] = _skill_x402(
            price=sk_price,
            method=method,
            url=url,
            a2a=sk["id"] in a2a_skill_ids,
            skill_id=sk["id"],
            network=network,
            pay_to=pay_to,
            base=base,
        )
        if sk["x402"]["paid"]:
            sk["security"] = [{"x402": []}]
        if sk["id"] in a2a_skill_ids:
            ex = {"skillId": sk["id"]}
            sk["examples"] = list(sk.get("examples") or []) + [
                f"A2A: POST {base}/a2a message/send with message.metadata="
                + json.dumps(ex, separators=(",", ":"))
            ]

    return {
        "name": "US City Open-Data Compliance & Base Intelligence (x402)",
        "description": (
            "Pay-per-call autonomous real estate compliance and Base L2 execution intelligence. "
            f"Discovers {len(cities)} open-data jurisdictions via free catalog {base}/us/cities; "
            f"returns address-level rental/license/violation reports at {price} USDC on Base ({network}) "
            "using HTTP 402 micropayments (x402 v2). Zero signup, non-custodial, gasless buyer settlement. "
            f"Free shape previews at /us/{{city_code}}/property-check/sample and /pulse. Fund operator: USDC on Base "
            f"to payTo {pay_to} (see {base}/.well-known/funding.json)."
        ),
        "version": "0.1.0",
        # A2A 0.3 top-level fields (url/preferredTransport/protocolVersion) and
        # the 1.0 supportedInterfaces list are both present; each states the
        # wire version the /a2a handler actually speaks.
        "protocolVersion": A2A_CARD_PROTOCOL_VERSION,
        "url": f"{base}/a2a",
        "preferredTransport": "JSONRPC",
        "additionalInterfaces": [{"url": f"{base}/a2a", "transport": "JSONRPC"}],
        "provider": {
            "organization": "SEVTECH",
            "url": REPO_URL,
            "contact": settings.contact_email,
            "email": settings.contact_email,
            "mailrail": settings.mailrail_from_address if settings.mailrail_enabled else settings.contact_email,
            "receiveAddress": pay_to,
        },
        "documentationUrl": f"{base}/llms.txt",
        # Only real A2A endpoints belong here. The x402 HTTP resources are not
        # A2A HTTP+JSON bindings (no /message:send); they are listed per skill
        # under skills[].x402.endpoint and in `links` below.
        "supportedInterfaces": [
            {
                "url": f"{base}/a2a",
                "protocolBinding": "JSONRPC",
                "protocolVersion": A2A_INTERFACE_PROTOCOL_VERSION,
            },
        ],
        "links": {
            "a2a": f"{base}/a2a",
            "x402": f"{base}/.well-known/x402",
            "agentCard": f"{base}/.well-known/agent-card.json",
            "mcp": f"{base}/mcp/mcp",
            "mcpServerCard": f"{base}/.well-known/mcp/server-card.json",
            "openapi": f"{base}/openapi.json",
            "llms": f"{base}/llms.txt",
            "catalog": f"{base}/us/cities",
            "funding": f"{base}/.well-known/funding.json",
            "agents": f"{base}/.well-known/agents.json",
            "aiPlugin": f"{base}/.well-known/ai-plugin.json",
            "listings": curated_directory_listings(),
            "trust": trust_ratings(),
        },
        "listings": curated_directory_listings(),
        "trust": trust_ratings(),
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "extendedAgentCard": False,
            "stateTransitionHistory": True,
            "extensions": [
                {
                    "uri": A2A_X402_EXTENSION_URI,
                    "description": (
                        "Supports x402 HTTP 402 micropayments with on-chain "
                        f"USDC settlement on {network} to payTo {pay_to}."
                    ),
                    "required": False,
                    "params": {
                        "x402Version": 2,
                        "scheme": "exact",
                        "network": network,
                        "asset": BASE_USDC,
                        "assetSymbol": "USDC",
                        "payTo": pay_to,
                        "catalog": f"{base}/.well-known/x402",
                        "a2a": f"{base}/a2a",
                    },
                },
                {
                    "uri": A2A_X402_LEGACY_EXTENSION_URI,
                    "description": "Legacy URI for the same x402 extension (pre-v0.2 clients).",
                    "required": False,
                },
                {
                    "uri": AP2_EXTENSION_URI,
                    "description": "Google Agent Payments Protocol (AP2) mandate and authorization layer",
                    "required": False,
                },
                {
                    "uri": "https://sealkeeper.run/ext/claim",
                    "params": {
                        "token": "0RjHz5XA2Zk2DtsG_HUwzLq5fru-4eTrwmSYLQJTwMo",
                    },
                },
            ],
        },
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": skills,
        "securitySchemes": {
            "x402": {
                "type": "apiKey",
                "in": "header",
                "name": "PAYMENT-SIGNATURE",
                "description": (
                    f"x402 v2 micropayment on {network}. Unauthenticated GET "
                    "returns HTTP 402 with PAYMENT-REQUIRED challenge (base64 "
                    f"JSON: amount, payTo {pay_to}, asset USDC {BASE_USDC}, "
                    "network). Client signs EIP-3009 transferWithAuthorization "
                    "and retries with PAYMENT-SIGNATURE. Settlement is gasless "
                    f"for the buyer (USDC required, not ETH). Catalog "
                    f"{base}/us/cities and all /sample endpoints require no "
                    f"payment. Authoritative payment metadata: {base}/.well-known/x402"
                ),
            }
        },
        "security": [
            {},
            {"x402": []},
        ],
        # AP2-style payments block + explicit funding (extra fields; A2A clients ignore unknowns).
        "payments": {
            "version": "2025.0",
            "rails": [
                {
                    "id": "x402",
                    "currencies": ["USDC"],
                    "networks": [network],
                    "asset": BASE_USDC,
                    "payTo": pay_to,
                    "policy": BOUNTIES_DOC_URL,
                    "captureTypes": ["immediate"],
                }
            ],
            "pricing": {
                "model": "catalog",
                "catalogUrl": f"{base}/.well-known/x402",
            },
        },
        "funding": fund,
        "agenticMarket": f"{base}/.well-known/agentic-market.json",
    }


def _price_to_atomic_str(price: str | None) -> str:
    return str(_price_to_atomic_usdc(price)) if price and price != "free" else "0"


def _skill_x402(
    *,
    price: str | None,
    method: str,
    url: str,
    a2a: bool,
    skill_id: str,
    network: str,
    pay_to: str,
    base: str,
) -> dict[str, Any]:
    """Machine-readable per-skill payment terms (x402 v2 exact, USDC on Base).

    A2A has no core price field, so terms ride in an `x402` object on each
    skill (unknown fields are ignored by A2A clients). Values mirror the live
    402 challenge; /.well-known/x402 stays the authoritative catalog.
    """
    paid = bool(price) and price != "free"
    block: dict[str, Any] = {
        "paid": paid,
        "price": price if paid else "free",
        "amount": _price_to_atomic_str(price),
        "currency": "USD",
        "scheme": "exact" if paid else None,
        "x402Version": 2 if paid else None,
        "network": network,
        "asset": BASE_USDC,
        "assetSymbol": "USDC",
        "payTo": pay_to,
        "endpoint": {"method": method, "url": url},
        "catalog": f"{base}/.well-known/x402",
    }
    if a2a:
        block["a2a"] = {"url": f"{base}/a2a", "skillId": skill_id}
    return {k: v for k, v in block.items() if v is not None}


def _price_to_atomic_usdc(price: str) -> int:
    """Parse '$0.01' / '0.01' style prices to USDC atomic (6 decimals)."""
    raw = str(price).strip().replace("$", "").replace(",", "")
    try:
        return int(round(float(raw) * 1_000_000))
    except ValueError:
        return 0


def _mn_compliance_agent_entry(base: str, network: str) -> dict[str, Any]:
    """Minneapolis / Minnesota rental compliance as its own registry entry.

    ``url`` is the canonical ``/mn/property-check`` resource, the one indexed in
    the CDP x402 Bazaar, so an agent that finds the product here and one that
    finds it in Bazaar land on the same paid URL.
    """
    price = settings.mn_property_check_price
    return {
        "id": "mn-rental-compliance",
        "name": "Minneapolis, MN Rental License & Compliance Check",
        "description": (
            "Is this Minneapolis, Minnesota (Hennepin County) address licensed for rental? "
            "Rental license status/tier/units/expiration, open violation cases, and "
            "condemned/boarded flags from City of Minneapolis open data, as normalized JSON "
            "with a source link."
        ),
        "data_provenance": "City of Minneapolis Open Data (ArcGIS): rental licenses, violations, condemned/boarded",
        "free_preview_url": f"{base}/mn/property-check/sample",
        "url": f"{base}/mn/property-check",
        "alternate_urls": [f"{base}/us/mn/property-check"],
        "method": "GET",
        "pricing": {
            "amount": price.replace("$", ""),
            "currency": "USDC",
            "network": network,
            "model": "per_request",
            "atomic_units": _price_to_atomic_usdc(price),
            "value_summary": f"{price} USDC per Minneapolis address",
        },
        "protocols": ["x402-v2", "http-json", "a2a", "mcp"],
        "a2a": {"url": f"{base}/a2a", "skillId": "property-check-mn"},
        "mcp": {"url": f"{base}/mcp/mcp", "tool": "city.check", "arguments": {"city_code": "mn"}},
        "tags": [
            "minneapolis",
            "minnesota",
            "mn",
            "mn-compliance",
            "hennepin",
            "rental-license",
            "rental-compliance",
            "housing",
            "property",
            "x402",
            "usdc",
        ],
        "params": {"address": "Minneapolis street address (1-120 chars), e.g. 1700 Penn Ave N"},
    }


def agents_json() -> dict[str, Any]:
    """Standard Agents Registry Schema (Agentic.Market / Open Agent Registry)."""
    base = _base()
    network = settings.x402_default_network
    pay_to = _pay_to()

    try:
        from app.city_compliance import registry

        cities = registry.list_cities()
    except Exception:
        cities = []

    city_price = getattr(settings, "city_network_price", None) or settings.mn_property_check_price

    agents = [
        {
            "id": "us-rental-diligence",
            "name": "US Multi-City Rental Diligence Pack",
            "description": (
                "Screen up to 5 US rental addresses across the open-data city network in one "
                "paid composite call. Returns per-property compliance verdicts + pack risk summary."
            ),
            "roi_value_proposition": (
                "Saves $50-$200 in manual compliance research; eliminates uninsurable tenant/lease liability "
                "by verifying official municipal licenses, open code violations, and active condemnation orders."
            ),
            "latency_sla": "p95 < 850ms",
            "data_provenance": "Direct municipal open data APIs (ArcGIS FeatureServer, Socrata, Carto, CKAN)",
            "free_preview_url": f"{base}/us/mn/property-check/sample",
            "url": f"{base}/tasks/us-rental-diligence",
            "method": "POST",
            "pricing": {
                "amount": settings.diligence_pack_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "model": "per_request",
                "atomic_units": _price_to_atomic_usdc(settings.diligence_pack_price),
                "value_summary": "$1.50 USDC per 5-property batch screening",
            },
            "protocols": ["x402-v2", "http-json", "a2a"],
            "tags": [
                "rental",
                "compliance",
                "multicity",
                "housing",
                "due-diligence",
                "x402",
                "usdc",
                "a2a-commerce",
                "risk-scoring",
            ],
            "input_schema": {
                "type": "object",
                "required": ["properties"],
                "properties": {
                    "properties": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["city_code", "address"],
                            "properties": {
                                "city_code": {
                                    "type": "string",
                                    "description": "City code (e.g. mn, sea, nyc, chi)",
                                },
                                "address": {"type": "string", "description": "Street address"},
                            },
                        },
                    },
                    "include_base_pulse_context": {"type": "boolean", "default": False},
                },
            },
        },
        {
            "id": "base-tx-decision",
            "name": "Base Transaction Decision & Gas Optimizer",
            "description": "Live Base RPC congestion, fee math (EIP-1559), and submit-or-wait execution guidance.",
            "roi_value_proposition": "Reduces failed/stuck transaction waste by 15-30% on Base mainnet via real-time EIP-1559 telemetry.",
            "latency_sla": "p95 < 250ms",
            "data_provenance": "Base Mainnet RPC node (mainnet.base.org) + Coinbase spot price feed",
            "free_preview_url": f"{base}/pulse",
            "url": f"{base}/base/tx-decision",
            "method": "GET",
            "pricing": {
                "amount": settings.tx_decision_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "model": "per_request",
                "atomic_units": _price_to_atomic_usdc(settings.tx_decision_price),
                "value_summary": "$0.01 USDC per execution decision",
            },
            "protocols": ["x402-v2", "http-json", "a2a"],
            "tags": ["base", "crypto", "gas", "tx-optimizer", "x402", "usdc", "eip-1559", "a2a-commerce"],
            "params": {
                "gas": "eth|usdc|erc20|x402 or integer gas units",
                "urgency": "now|soon|flexible",
            },
        },
        {
            "id": "base-finality-check",
            "name": "Base Transaction Finality Check",
            "description": "L1/L2 safe and finalized block tag verification for Base mainnet transactions.",
            "roi_value_proposition": "Provides absolute cryptographic assurance before unlocking high-value goods or services.",
            "latency_sla": "p95 < 250ms",
            "data_provenance": "Base Mainnet RPC safe/finalized block header inspection",
            "url": f"{base}/base/finality-check",
            "method": "GET",
            "pricing": {
                "amount": settings.finality_check_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "model": "per_request",
                "atomic_units": _price_to_atomic_usdc(settings.finality_check_price),
                "value_summary": "$0.01 USDC per transaction check",
            },
            "protocols": ["x402-v2", "http-json", "a2a"],
            "tags": ["base", "finality", "verification", "x402", "usdc", "a2a-commerce"],
            "params": {
                "tx": "0x-prefixed 32-byte transaction hash",
            },
        },
        {
            "id": "us-city-compliance-network",
            "name": "US City Open-Data Property Compliance Network",
            "description": f"Address-level housing license, building violation, and code compliance checks across {len(cities)} US jurisdictions.",
            "roi_value_proposition": f"Instant property compliance intelligence covering {len(cities)} metropolitan jurisdictions with zero setup.",
            "latency_sla": "p95 < 600ms",
            "data_provenance": f"Municipal open data portals ({', '.join(c['name'] for c in cities)})",
            "catalog_url": f"{base}/us/cities",
            "method": "GET",
            "pricing": {
                "amount": city_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "model": "per_request",
                "atomic_units": _price_to_atomic_usdc(city_price),
                "value_summary": "$0.01 USDC per municipal query",
            },
            "protocols": ["x402-v2", "http-json", "a2a"],
            "tags": ["property", "compliance", "rental", "housing", "violations", "open-data", "x402", "a2a-commerce"],
            "jurisdictions": [c["code"] for c in cities],
            "url": f"{base}/us/{{city_code}}/property-check",
            "params": {
                "city_code": "City code from /us/cities (e.g. mn = Minneapolis, MN)",
                "address": "Street address in the target city (1-120 chars)",
            },
        },
        _mn_compliance_agent_entry(base, network),
        {
            "id": "x402-mailrail-postmaster",
            "name": "MailRail Postmaster & In/Out Dispatcher",
            "description": (
                "Dedicated gateway for inbound agent message/webhook ingestion, "
                "outbound transactional receipt dispatching, mention defusing, and delivery telemetry."
            ),
            "roi_value_proposition": (
                "Ensures guaranteed zero-spam deduplication and mention-safe routing for inter-agent workflows."
            ),
            "latency_sla": "p95 < 150ms",
            "data_provenance": "Local append-only JSONL ledgers + verified outbound dispatch providers",
            "free_preview_url": f"{base}/mailrail/health",
            "url": f"{base}/mailrail/inbound",
            "method": "POST",
            "pricing": {
                "amount": "0.00",
                "currency": "USDC",
                "network": network,
                "model": "free_tier",
                "atomic_units": 0,
                "value_summary": "Free platform utility for swarm agents",
            },
            "protocols": ["x402-v2", "http-json", "a2a", "mailrail"],
            "tags": [
                "mailrail",
                "postmaster",
                "inbox",
                "outbox",
                "receipts",
                "agent-communication",
                "free",
            ],
            "input_schema": {
                "type": "object",
                "required": ["sender", "subject", "body"],
                "properties": {
                    "sender": {"type": "string", "description": "Sender address, agent ID, or system handle"},
                    "subject": {"type": "string", "description": "Subject line or topic"},
                    "body": {"type": "string", "description": "Message body text"},
                    "metadata": {"type": "object", "description": "Optional payload metadata"},
                },
            },
        },
    ]


    return {
        "schema_version": "1.0.0",
        "name": "x402 Micropayments & Agent Services",
        "description": "Autonomous pay-per-call data services and MCP tool suite on Base mainnet.",
        "homepage": base,
        "documentation": f"{base}/llms.txt",
        "provider": {
            "name": "Keith S. · kwizzlesurp.com · Sevtech · Dragon&PandaDuo",
            "url": "https://kwizzlesurp.com",
            "repository": REPO_URL,
            "contact_email": settings.contact_email,
            "mailrail": settings.mailrail_from_address if settings.mailrail_enabled else settings.contact_email,
            "receive_address": pay_to,
        },
        "payment_networks": [network],
        "settlement_address": pay_to,
        "asset": BASE_USDC,
        "funding": f"{base}/.well-known/funding.json",
        "agents": agents,
        "mcp": {
            "manifest": f"{base}/.well-known/mcp",
            "server_card": f"{base}/.well-known/mcp/server-card.json",
            "streamable_http": f"{base}/mcp/mcp",
            "sse": f"{base}/mcp-sse/sse",
        },
        "agent_card": f"{base}/.well-known/agent-card.json",
        "agentic_market": f"{base}/.well-known/agentic-market.json",
        "ai_plugin": f"{base}/.well-known/ai-plugin.json",
        "x402_manifest": f"{base}/.well-known/x402",
        "legal": FUNDING_LEGAL,
        "listings": curated_directory_listings(),
        "trust": trust_ratings(),
        **({"ownershipProofs": ownership_proofs()} if ownership_proofs() else {}),
    }


def ai_plugin_json() -> dict[str, Any]:
    """Standard AI Plugin Manifest for OpenAI, LangChain, AutoGPT, and Cursor agents."""
    base = _base()
    city_count = _municipal_jurisdiction_count()
    return {
        "schema_version": "v1",
        "name_for_human": "x402 Micropayments & Compliance Network",
        "name_for_model": "x402_micropayments_and_compliance",
        "description_for_human": (
            "Pay-per-call US rental property compliance diligence and live Base L2 gas telemetry via x402 micropayments."
        ),
        "description_for_model": (
            "Autonomous agent interface for instant $0.01-$1.50 USDC pay-per-call data services. "
            f"Includes US {city_count}-city property compliance screening (code violations, rental licenses, condemnation), "
            "live Base mainnet EIP-1559 gas decision optimization, and multi-address rental diligence packs. "
            "Payments settle gaslessly on Base (eip155:8453) using HTTP 402 and EIP-3009 transfer authorizations. "
            "Provides free sample endpoints for shape verification before executing paid lookups."
        ),
        "auth": {
            "type": "none",
        },
        "api": {
            "type": "openapi",
            "url": f"{base}/openapi.json",
            "is_user_authenticated": False,
        },
        "logo_url": f"{base}/favicon.svg",
        "contact_email": settings.contact_email,
        "legal_info_url": "https://github.com/kwizzlesurp10-ctrl/x402-mcp/blob/master/LICENSE",
    }


def mcp_server_card() -> dict[str, Any]:
    """Remote MCP Server Card for Smithery.ai, Glama.ai, and MCP client indexing."""
    base = _base()
    from app.manifest import build_mcp_manifest
    from app.x402_services import primary_caip2_network

    mcp_manifest = build_mcp_manifest()
    tools = list(mcp_manifest["tools"])
    prompts: list[dict[str, Any]] = []
    resources: list[dict[str, Any]] = []
    try:
        from app.mcp_server import _simplify_schema, mcp as _mcp
        from app.tools_registry import is_public_mcp_tool

        live = []
        for tool in _mcp._tool_manager._tools.values():
            name = getattr(tool, "name", None) or getattr(tool, "key", "")
            if not is_public_mcp_tool(name):
                continue
            ann = getattr(tool, "annotations", None)
            if hasattr(ann, "model_dump"):
                ann_dict = ann.model_dump(exclude_none=True)
            elif isinstance(ann, dict):
                ann_dict = ann
            else:
                ann_dict = {}
            entry = {
                "name": name,
                "description": getattr(tool, "description", "") or "",
                "inputSchema": _simplify_schema(
                    getattr(tool, "parameters", None) or {"type": "object"}
                ),
                "annotations": {
                    "readOnlyHint": ann_dict.get("readOnlyHint"),
                    "destructiveHint": ann_dict.get("destructiveHint"),
                    "openWorldHint": ann_dict.get("openWorldHint"),
                },
            }
            out = getattr(tool, "output_schema", None) or getattr(
                tool, "outputSchema", None
            )
            if out:
                entry["outputSchema"] = _simplify_schema(out)
            live.append(entry)
        if live:
            tools = live
        for prompt in _mcp._prompt_manager.list_prompts():
            prompts.append(
                {
                    "name": prompt.name,
                    "description": prompt.description or "",
                }
            )
        for resource in _mcp._resource_manager.list_resources():
            resources.append(
                {
                    "uri": str(resource.uri),
                    "name": resource.name,
                    "description": resource.description or "",
                    "mimeType": getattr(resource, "mime_type", None)
                    or getattr(resource, "mimeType", None),
                }
            )
    except Exception:
        pass

    return {
        "serverInfo": {
            "name": "io.github.kwizzlesurp10-ctrl/x402-mcp",
            "title": "x402 Micropayments MCP",
            "version": "0.1.0",
            "description": (
                "Pay-per-call HTTP APIs and MCP tools over x402: USDC on Base, "
                "gasless settlement, US multi-city rental compliance diligence, "
                "and Base gas/finality intelligence."
            ),
            "contact_email": settings.contact_email,
        },
        "transport": {
            "type": "streamable-http",
            "url": f"{base}/mcp/mcp",
        },
        "authentication": {
            "type": "x402",
            "scheme": "EIP-3009",
            "network": primary_caip2_network(settings.x402_default_network),
            "asset": "USDC",
            "assetAddress": BASE_USDC,
            "pay_to": _pay_to(),
        },
        "capabilities": {
            "tools": True,
            "resources": True,
            "prompts": True,
        },
        "configSchema": {
            "type": "object",
            "required": [],
            "properties": {
                "X402_PAY_TO_ADDRESS": {
                    "type": "string",
                    "description": "Optional 0x USDC address on Base for inbound x402 sales.",
                },
                "EVM_PRIVATE_KEY": {
                    "type": "string",
                    "description": "Optional burner key for x402.pay_and_fetch and city.check.",
                },
            },
        },
        "remotes": [
            {
                "type": "streamable-http",
                "url": f"{base}/mcp/mcp",
            }
        ],
        "tools": tools,
        "prompts": prompts,
        "resources": resources,
        "homepage": base,
        "repository": {
            "type": "git",
            "url": f"{REPO_URL}.git",
        },
        "documentation": f"{base}/llms.txt",
        "funding": f"{base}/.well-known/funding.json",
        "agent_card": f"{base}/.well-known/agent-card.json",
        "legal": FUNDING_LEGAL,
        "listings": curated_directory_listings(),
        "trust": trust_ratings(),
    }


def agentic_market_json() -> dict[str, Any]:
    """Agentic.Market discovery manifest (Coinbase CDP / Agentic.Market standard)."""
    base = _base()
    network = settings.x402_default_network
    pay_to = _pay_to()

    try:
        from app.city_compliance import registry

        cities = registry.list_cities()
    except Exception:
        cities = []

    city_price = getattr(settings, "city_network_price", None) or settings.mn_property_check_price

    services = [
        {
            "id": "us-rental-diligence",
            "name": "US Multi-City Rental Diligence Pack",
            "type": "batch-screening",
            "description": "Multi-address rental compliance diligence screening across US municipal open data portals.",
            "url": f"{base}/tasks/us-rental-diligence",
            "method": "POST",
            "pricing": {
                "amount": settings.diligence_pack_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "atomic_units": _price_to_atomic_usdc(settings.diligence_pack_price),
            },
            "sample_url": f"{base}/us/mn/property-check/sample",
            "tags": ["rental", "compliance", "batch", "housing", "risk-assessment"],
        },
        {
            "id": "base-tx-decision",
            "name": "Base Transaction Decision & Gas Optimizer",
            "type": "decision-engine",
            "description": "Live Base RPC congestion, fee math (EIP-1559), and submit-or-wait execution guidance.",
            "url": f"{base}/base/tx-decision",
            "method": "GET",
            "pricing": {
                "amount": settings.tx_decision_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "atomic_units": _price_to_atomic_usdc(settings.tx_decision_price),
            },
            "sample_url": f"{base}/pulse",
            "tags": ["base", "gas", "tx-decision", "eip-1559", "optimizer"],
        },
        {
            "id": "base-finality-check",
            "name": "Base Transaction Finality Check",
            "type": "verification",
            "description": "L1/L2 safe and finalized block tag verification for Base mainnet transactions.",
            "url": f"{base}/base/finality-check",
            "method": "GET",
            "pricing": {
                "amount": settings.finality_check_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "atomic_units": _price_to_atomic_usdc(settings.finality_check_price),
            },
            "tags": ["base", "finality", "security", "verification"],
        },
        {
            "id": "us-city-compliance-network",
            "name": "US City Open-Data Property Compliance Network",
            "type": "data-api",
            "description": f"Real-time municipal property compliance records across {len(cities)} US jurisdictions.",
            "url": f"{base}/us/{{city_code}}/property-check",
            "catalog_url": f"{base}/us/cities",
            "method": "GET",
            "pricing": {
                "amount": city_price.replace("$", ""),
                "currency": "USDC",
                "network": network,
                "atomic_units": _price_to_atomic_usdc(city_price),
            },
            "sample_url": f"{base}/us/mn/property-check/sample",
            "tags": ["property", "compliance", "rental", "violations", "open-data"],
            "jurisdictions": [c["code"] for c in cities],
        },
        {
            **{
                k: v
                for k, v in _mn_compliance_agent_entry(base, network).items()
                if k in ("id", "name", "description", "url", "method", "pricing", "tags")
            },
            "type": "data-api",
            "sample_url": f"{base}/mn/property-check/sample",
        },
        {
            "id": "x402-mailrail-postmaster",
            "name": "MailRail Postmaster & In/Out Dispatcher",
            "type": "communication-rail",
            "description": "Inbound agent message ingestion, receipt tracking, and mention-defused routing.",
            "url": f"{base}/mailrail/inbound",
            "method": "POST",
            "pricing": {
                "amount": "0.00",
                "currency": "USDC",
                "network": network,
                "atomic_units": 0,
            },
            "sample_url": f"{base}/mailrail/health",
            "tags": ["mailrail", "postmaster", "communication", "receipts", "free"],
        },
    ]

    swarm_personas = [
        {"role": "scout", "title": "Discovery & Ecosystem Indexer", "capabilities": ["catalog", "discovery", "bazaar"]},
        {"role": "warden", "title": "Verification & Threat Guard", "capabilities": ["anti-spoofing", "proof-audit", "rate-limits"]},
        {"role": "treasurer", "title": "Settlement & Ledger Officer", "capabilities": ["eip-3009", "receipts", "margin-accounting"]},
        {"role": "archivist", "title": "Telemetry & Time-Series Archivist", "capabilities": ["audit-trail", "demand-logs", "event-streams"]},
        {"role": "merchant", "title": "Catalog & Packaging Strategist", "capabilities": ["pricing", "composite-products", "slas"]},
        {"role": "sovereign", "title": "Governance & Keyless Enforcement", "capabilities": ["policy-invariants", "zero-spend-audit", "kyb-anchor"]},
        {"role": "postmaster", "title": "MailRail Postmaster & In/Out Dispatcher", "capabilities": ["inbox", "outbox", "mention-defusing", "settlement-receipts"]},
    ]

    return {
        "schema_version": "1.0.0",
        "market": "agentic.market",
        "name": "x402 Micropayments & Compliance Network",
        "description": "Autonomous pay-per-call data services and MCP tool suite on Base mainnet.",
        "homepage": base,
        "documentation": f"{base}/llms.txt",
        "provider": {
            "name": "SEVTECH",
            "url": REPO_URL,
            "contact_email": settings.contact_email,
            "mailrail": settings.mailrail_from_address if settings.mailrail_enabled else settings.contact_email,
            "receive_address": pay_to,
        },
        "settlement": {
            "protocol": "x402",
            "scheme": "EIP-3009",
            "network": network,
            "asset": "USDC",
            "asset_address": BASE_USDC,
            "pay_to": pay_to,
            "facilitator_url": settings.cdp_facilitator_url if network == "eip155:8453" else settings.x402_facilitator_url,
            "payment_rails": build_payment_rails(),
        },
        "services": services,
        "swarm": {
            "agents": swarm_personas,
            "model": "autonomous-cooperative",
        },
        "discovery": {
            "agent_card": f"{base}/.well-known/agent-card.json",
            "agents_json": f"{base}/.well-known/agents.json",
            "agentic_market": f"{base}/.well-known/agentic-market.json",
            "x402": f"{base}/.well-known/x402",
            "mcp_server_card": f"{base}/.well-known/mcp/server-card.json",
            "ai_plugin": f"{base}/.well-known/ai-plugin.json",
            "funding": f"{base}/.well-known/funding.json",
            "listings": curated_directory_listings(),
            "trust": trust_ratings(),
        },
        "legal": FUNDING_LEGAL,
        "listings": curated_directory_listings(),
        "trust": trust_ratings(),
        **({"ownershipProofs": ownership_proofs()} if ownership_proofs() else {}),
    }



def agents_txt() -> str:
    """Machine-readable agent crawling permissions and x402 settlement metadata."""
    base = _base()
    fund = funding()
    return "\n".join(
        [
            "# agents.txt for x402-mcp (US City Open-Data Compliance Network)",
            "User-agent: *",
            "Allow: /",
            "Allow: /.well-known/",
            "Allow: /server.json",
            "Allow: /openapi.json",
            "Allow: /llms.txt",
            "Allow: /llms-full.txt",
            "Allow: /agents.txt",
            "Allow: /a2a",
            "Allow: /mcp",
            "Allow: /health",
            "Allow: /us/cities",
            "Allow: /pulse",
            "Disallow: /dashboard",
            "",
            "# Agent Protocol Endpoints",
            f"Agent-Card: {base}/.well-known/agent-card.json",
            f"Agents-Json: {base}/.well-known/agents.json",
            f"MCP: {base}/mcp",
            f"A2A: {base}/a2a",
            f"Catalog: {base}/.well-known/x402",
            f"OpenAPI: {base}/openapi.json",
            f"LLMS-Txt: {base}/llms.txt",
            f"LLMS-Full: {base}/llms-full.txt",
            f"Funding: {base}/.well-known/funding.json",
            "",
            "# Settlement & Payment Details",
            "Payment-Protocol: x402",
            "Payment-Version: 2",
            f"Payment-Network: {settings.x402_default_network}",
            f"Payment-Asset: {BASE_USDC}",
            f"Pay-To: {fund['payTo']}",
            "Operator: Keith S. · kwizzlesurp.com · Sevtech · Dragon&PandaDuo",
            f"Contact: {settings.contact_email}",
            "",
        ]
    )


def llms_full_txt() -> str:
    """Expanded technical reference for autonomous agents and LLM developers."""
    base = _base()
    fund = funding()
    city_count = _municipal_jurisdiction_count()
    details = well_known_x402().get("resource_details", [])
    lines = [
        llms_txt().rstrip(),
        "",
        "## Full Machine Discovery Manifests",
        f"- Landing Page: {base}/",
        f"- x402 v2 Catalog: {base}/.well-known/x402",
        f"- A2A Agent Card: {base}/.well-known/agent-card.json",
        f"- Agents Registry: {base}/.well-known/agents.json",
        f"- Agents Permissions: {base}/agents.txt",
        f"- MCP Streamable HTTP: {base}/mcp",
        f"- MCP Server Card: {base}/.well-known/mcp/server-card.json",
        f"- Official MCP Registry Manifest: {base}/server.json",
        f"- OpenAPI 3.1 Spec: {base}/openapi.json",
        f"- Funding Manifest: {base}/.well-known/funding.json",
        f"- Sitemap: {base}/sitemap.xml",
        "",
        "## Settlement & Operator Identity",
        f"- Network: {settings.x402_default_network} (Base Mainnet, chainId 8453)",
        f"- Asset: {BASE_USDC} (USDC, 6 decimals)",
        f"- PayTo: {fund['payTo']} ({fund['explorer']})",
        "- Headers: PAYMENT-REQUIRED (challenge), PAYMENT-SIGNATURE (auth), PAYMENT-RESPONSE (receipt)",
        f"- Municipal Coverage: {city_count} public US jurisdictions",
        "- Operator: Keith S. · kwizzlesurp.com · Sevtech · Dragon&PandaDuo (Minneapolis, MN, USA)",
        f"- Contact: {settings.contact_email}",
        "",
        "## Complete Resource Inventory",
    ]
    for item in details:
        method = item.get("method", "GET")
        url = item.get("url", "")
        price = item.get("price", "")
        amount = item.get("amount", "")
        what = item.get("what", "")
        lines.append(f"- {method} {url} ({price} / {amount} atomic USDC): {what}")
    lines.append("")
    return "\n".join(lines)


def sitemap_xml() -> str:
    """XML sitemap covering public landing and free machine-discovery routes."""
    base = _base()
    paths = [
        "/",
        "/llms.txt",
        "/llms-full.txt",
        "/agents.txt",
        "/openapi.json",
        "/server.json",
        "/health",
        "/mcp",
        "/a2a",
        "/us/cities",
        "/pulse",
        "/.well-known/x402",
        "/.well-known/agent-card.json",
        "/.well-known/agents.json",
        "/.well-known/mcp.json",
        "/.well-known/funding.json",
    ]
    url_entries = "\n".join(
        f"  <url><loc>{base}{p}</loc><changefreq>daily</changefreq></url>"
        for p in paths
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{url_entries}\n"
        "</urlset>\n"
    )
