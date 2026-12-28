"""HTTP-facing ledger ↔ on-chain reconciliation (read-only)."""

from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.ledger_io import operator_wallet_set, read_ledger_rows
from app.ledger_quality import sales_rows

log = logging.getLogger("x402")


def build_reconcile_report(*, lookback_hours: float) -> dict[str, Any]:
    """Scan Base USDC transfers to payTo and diff against the revenue ledger."""
    from scripts.ledger_chain_reconcile import fetch_chain_strangers, reconcile_payments
    from scripts.payto_shared import BASE_USDC, DEFAULT_PAY_TO, blocks_for_hours
    from scripts.sale_watch_base import latest_block_number, rpc_call
    from scripts.sale_watch_detect import external_sales_from_ledger_rows, normalize_wallet

    pay_to = (settings.x402_pay_to_address or DEFAULT_PAY_TO).strip().lower()
    usdc = BASE_USDC
    our_wallets = operator_wallet_set()
    rows = read_ledger_rows("revenue", limit=None)
    ledger_sales = external_sales_from_ledger_rows(rows, our_wallets, lookback=None)

    try:
        latest = latest_block_number(rpc_call)
        window = blocks_for_hours(lookback_hours)
        start = max(0, latest - window)
        chain = fetch_chain_strangers(
            rpc_call,
            usdc=usdc,
            pay_to=pay_to,
            our_wallets={normalize_wallet(w) for w in our_wallets},
            start_block=start,
            end_block=latest,
        )
        rpc_ok = True
        rpc_error: str | None = None
    except Exception as exc:  # noqa: BLE001 — surface RPC failure in JSON
        log.warning("ledger reconcile chain scan failed", exc_info=True)
        chain = []
        rpc_ok = False
        rpc_error = f"{type(exc).__name__}: {exc}"
        latest = None
        start = None

    report = reconcile_payments(chain, ledger_sales, rows)
    payload = report.to_json()
    payload["pay_to"] = pay_to
    payload["lookback_hours"] = lookback_hours
    payload["chain_scan_ok"] = rpc_ok
    if rpc_error:
        payload["chain_scan_error"] = rpc_error
    if latest is not None:
        payload["end_block"] = latest
        payload["start_block"] = start
    verified = sales_rows(rows, operator_wallets=our_wallets)
    payload["storefront_settled_rows"] = len(verified)
    payload["note"] = (
        "missing_from_ledger are real USDC transfers to payTo with no matching "
        "row in x402-mcp's ledger (often sibling services sharing the cashier)."
    )
    return payload