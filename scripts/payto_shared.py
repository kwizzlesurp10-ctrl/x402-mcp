"""Constants and heuristics for the canonical Base USDC payTo (stdlib only)."""

from __future__ import annotations

BASE_MAINNET = "eip155:8453"
BASE_USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
DEFAULT_PAY_TO = "0x0d25A44f74868eCE53B305C97139CF4B62963410"

# Measured on Base mainnet 2026-12: ~18k blocks/hour (do not use the 2s-target 1800/h).
BLOCKS_PER_HOUR = 18_000

SHARED_PAYTO_SERVICES: tuple[tuple[str, float, str], ...] = (
    ("alpha-sentinel-mcp.vercel.app", 0.005, "fetch_price"),
    ("x402orcle.vercel.app", 0.01, "oracle call"),
    ("x402-crediting-swarm.vercel.app", 0.01, "swarm tool"),
    ("apexseo (shared payTo)", 0.01, "crawlers"),
    ("x402-mcp.onrender.com", 0.01, "storefront SKU"),
    ("x402-mcp.onrender.com", 0.001, "storefront SKU"),
)

KNOWN_GAP_TXS: frozenset[str] = frozenset(
    {
        "0x0f1fcff017c85b0f8ca5fe78823d7fdc204af2b550976591e10d78ffc3e85efd",
        "0x30e08446a6cae325c56de9923a9a4ebb3ac92534d7c76df059b21b887e6ac11a",
    }
)


def blocks_for_hours(hours: float) -> int:
    return max(1, int(max(0.0, hours) * BLOCKS_PER_HOUR))


def infer_source_service(
    amount_usdc: float,
    *,
    product_id: str | None = None,
    in_storefront_ledger: bool = False,
) -> str | None:
    if in_storefront_ledger or product_id:
        return "x402-mcp.onrender.com"
    rounded = round(amount_usdc, 6)
    if rounded == 0.005:
        return "alpha-sentinel-mcp.vercel.app"
    if rounded == 0.01:
        return "shared payTo ($0.01 — x402-mcp / x402orcle / swarm / apexseo)"
    matches = [host for host, price, _ in SHARED_PAYTO_SERVICES if price == rounded]
    if len(matches) == 1:
        return matches[0]
    if matches:
        return matches[0]
    return None


def infer_source_hint(amount_usdc: float, *, product_id: str | None = None) -> str | None:
    if product_id:
        return product_id
    rounded = round(amount_usdc, 6)
    for _host, price, hint in SHARED_PAYTO_SERVICES:
        if price == rounded:
            return hint
    return None


def normalize_tx(tx: object) -> str:
    text = str(tx or "").strip().lower()
    if text and not text.startswith("0x"):
        text = "0x" + text
    return text


def ledger_tx_index(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in rows:
        tx = normalize_tx(row.get("tx"))
        if not tx or tx in out:
            continue
        out[tx] = row
    return out