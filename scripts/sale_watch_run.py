"""Entry point for the sale-watch GitHub Action (stdlib + gh only)."""

from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

if __package__:
    from scripts.alerts import Alerter, event_key
    from scripts.sale_watch_base import (
        RpcInfrastructureError,
        fetch_transfer_logs,
        latest_block_number,
        rpc_call,
    )
    from scripts.sale_watch_detect import (
        StrangerPayment,
        external_sales_from_ledger_rows,
        fetch_ledger_revenue,
        merge_stranger_payments,
        normalize_wallet,
        strangers_from_transfer_logs,
    )
else:
    from alerts import Alerter, event_key
    from sale_watch_base import (
        RpcInfrastructureError,
        fetch_transfer_logs,
        latest_block_number,
        rpc_call,
    )
    from sale_watch_detect import (
        StrangerPayment,
        external_sales_from_ledger_rows,
        fetch_ledger_revenue,
        merge_stranger_payments,
        normalize_wallet,
        strangers_from_transfer_logs,
    )


def _wallet_set(raw: str) -> set[str]:
    return {normalize_wallet(w) for w in raw.split(",") if w.strip()}


def _chain_lookback_blocks() -> int:
    from scripts.payto_shared import blocks_for_hours

    hours = float(os.environ.get("CHAIN_LOOKBACK_HOURS", "336"))
    return blocks_for_hours(hours)


def _chain_strangers(
    usdc: str, pay_to: str, our_wallets: set[str]
) -> tuple[list[StrangerPayment], bool, int | None, int | None]:
    from scripts.sale_watch_cursor import resolve_scan_range, write_cursor

    try:
        latest = latest_block_number(rpc_call)
        hours = float(os.environ.get("CHAIN_LOOKBACK_HOURS", "336"))
        start, end, mode = resolve_scan_range(
            rpc_call, latest=latest, lookback_hours=hours
        )
        logs = fetch_transfer_logs(
            rpc_call,
            usdc=usdc,
            pay_to=pay_to,
            start_block=start,
            end_block=end,
        )
    except RpcInfrastructureError as exc:
        print(f"::warning::Base RPC unavailable; chain scan skipped: {exc}")
        return [], False, None, None
    except Exception as exc:  # noqa: BLE001 — head-lag / client errors become warnings
        print(f"::warning::chain scan failed: {exc}")
        return [], False, None, None

    strangers = strangers_from_transfer_logs(logs, our_wallets)
    print(
        f"chain: {mode} scan {start}->{end} ({end - start} blocks); "
        f"{len(logs)} payments in, {len(strangers)} from strangers"
    )
    if mode == "incremental" or os.environ.get("SALE_WATCH_PERSIST_CURSOR", "1") == "1":
        try:
            write_cursor(end)
        except OSError as exc:
            print(f"::warning::could not persist sale-watch cursor: {exc}")
    return strangers, True, start, end


def _ledger_lookback() -> timedelta:
    hours = float(os.environ.get("LEDGER_LOOKBACK_HOURS", "12"))
    return timedelta(hours=max(0.0, hours))


def _ledger_strangers(our_wallets: set[str]) -> tuple[list[StrangerPayment], bool]:
    base_url = os.environ.get("STOREFRONT_URL", "https://x402-mcp.onrender.com")
    try:
        rows = fetch_ledger_revenue(base_url)
    except RuntimeError as exc:
        print(f"::warning::{exc}")
        return [], False

    # Ledger supplements chain (product_id) when RPC fails; do not cap chain-primary
    # detection to the ledger lookback window.
    strangers = external_sales_from_ledger_rows(rows, our_wallets, lookback=None)
    print(f"ledger: {len(rows)} revenue rows, {len(strangers)} external settled sales")
    return strangers, True


def main() -> int:
    pay_to = os.environ["PAY_TO"].lower()
    usdc = os.environ["USDC"]
    our_wallets = _wallet_set(os.environ["OUR_WALLETS"])
    repo = os.environ["GH_REPO"]

    chain, chain_ok, scan_start, scan_end = _chain_strangers(usdc, pay_to, our_wallets)
    ledger, ledger_ok = _ledger_strangers(our_wallets)
    if not chain_ok and not ledger_ok:
        print("no detection source succeeded; exiting without alerts")
        return 0

    strangers = merge_stranger_payments(chain, ledger)
    print(f"merged {len(strangers)} unique external sale(s)")

    dry_run = os.environ.get("SALE_WATCH_DRY_RUN", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if dry_run:
        payload = [
            {
                "tx": s.tx,
                "amount_usdc": s.amount_usdc,
                "payer": s.payer,
                "source": s.source,
                "source_service": s.source_service,
                "product_id": s.product_id,
                "block": s.block,
            }
            for s in strangers
        ]
        print(json.dumps({"dry_run": True, "sales": payload}, indent=2))
        from scripts.payto_shared import KNOWN_GAP_TXS, normalize_tx
        from scripts.sale_watch_base import rpc_call as _rpc

        seen = {normalize_tx(s.tx) for s in strangers}
        missing_in_merge = [tx for tx in KNOWN_GAP_TXS if normalize_tx(tx) not in seen]
        in_range_but_missing: list[str] = []
        if scan_start is not None and scan_end is not None:
            for tx in missing_in_merge:
                receipt = _rpc("eth_getTransactionReceipt", [tx])
                if not receipt or not receipt.get("blockNumber"):
                    continue
                block = int(receipt["blockNumber"], 16)
                if scan_start <= block <= scan_end:
                    in_range_but_missing.append(tx)
        if in_range_but_missing:
            print(
                "::warning::expected gap txs in scan range but not merged: "
                f"{in_range_but_missing}"
            )
        elif missing_in_merge:
            print(
                "gap txs not in merged set (outside incremental window until bootstrap): "
                f"{missing_in_merge}"
            )
        else:
            print("known gap txs present in merged set")
        return 0

    max_per_run = int(os.environ.get("MAX_SALE_ALERTS_PER_RUN", "15"))
    alerter = Alerter(repo, "sale", max_alerts_per_run=max_per_run)

    for sale in strangers:
        product_line = (
            f"- **Product:** `{sale.product_id}`\n" if sale.product_id else ""
        )
        block_line = (
            f"- **Block:** {sale.block}\n" if sale.block is not None else ""
        )
        service_line = (
            f"- **Likely service:** `{sale.source_service}`\n"
            if sale.source_service
            else ""
        )
        if sale.source in ("ledger", "chain+ledger"):
            ledger_note = "- **Ledger:** row present on x402-mcp\n"
        else:
            ledger_note = (
                "- **Ledger:** no x402-mcp row (sibling service or missed write)\n"
            )
        alerter.alert(
            event_key("sale", sale.tx),
            f"\U0001F4B0 External sale: ${sale.amount_usdc:.4f} USDC from {sale.payer[:10]}…",
            f"A wallet that is not ours paid the shared payTo "
            f"(detection: {sale.source}).\n\n"
            f"- **Amount:** ${sale.amount_usdc:.6f} USDC\n"
            f"- **From:** `{sale.payer}`\n"
            f"- **To (pay_to):** `{pay_to}`\n"
            f"{service_line}"
            f"{product_line}"
            f"{ledger_note}"
            f"- **Tx:** https://basescan.org/tx/{sale.tx}\n"
            f"{block_line}\n"
            f"Cross-check /ledger/revenue and /ledger/reconcile for product fit. "
            f"Close this issue once acknowledged.",
        )

    print(alerter.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())