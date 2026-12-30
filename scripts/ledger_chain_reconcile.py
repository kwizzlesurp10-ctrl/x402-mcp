"""Read-only reconciliation: Base USDC transfers to payTo vs ledger rows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from scripts.payto_shared import infer_source_service, ledger_tx_index, normalize_tx
from scripts.sale_watch_detect import merge_stranger_payments, strangers_from_transfer_logs


@dataclass(frozen=True, slots=True)
class ReconcilePayment:
    payer: str
    amount_usdc: float
    tx: str
    block: int | None
    product_id: str | None
    source: str
    source_service: str | None
    in_ledger: bool


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    ledger_rows: int
    onchain_external: int
    missing_from_ledger: list[ReconcilePayment]
    ledger_without_matching_transfer: list[str]

    def to_json(self) -> dict[str, Any]:
        def _pay(p: ReconcilePayment) -> dict[str, Any]:
            return {
                "payer": p.payer,
                "amount_usdc": p.amount_usdc,
                "tx": p.tx,
                "block": p.block,
                "product_id": p.product_id,
                "source": p.source,
                "source_service": p.source_service,
                "in_ledger": p.in_ledger,
            }

        return {
            "ledger_rows": self.ledger_rows,
            "onchain_external": self.onchain_external,
            "missing_from_ledger": [_pay(p) for p in self.missing_from_ledger],
            "ledger_without_matching_transfer": self.ledger_without_matching_transfer,
        }


def merge_chain_and_ledger(
    chain: list[Any],
    ledger_sales: list[Any],
    *,
    ledger_rows: list[dict[str, Any]] | None = None,
) -> list[ReconcilePayment]:
    merged = merge_stranger_payments(chain, ledger_sales)
    index = ledger_tx_index(ledger_rows or [])
    out: list[ReconcilePayment] = []
    for sale in merged:
        tx = normalize_tx(sale.tx)
        row = index.get(tx)
        in_ledger = row is not None
        product = sale.product_id or (
            str(row.get("product_id")) if row and row.get("product_id") else None
        )
        svc = infer_source_service(
            sale.amount_usdc, product_id=product, in_storefront_ledger=in_ledger
        )
        out.append(
            ReconcilePayment(
                payer=sale.payer,
                amount_usdc=sale.amount_usdc,
                tx=sale.tx,
                block=sale.block,
                product_id=product,
                source=sale.source,
                source_service=svc,
                in_ledger=in_ledger,
            )
        )
    return out


def reconcile_payments(
    chain: list[Any],
    ledger_sales: list[Any],
    ledger_rows: list[dict[str, Any]],
) -> ReconcileReport:
    merged = merge_chain_and_ledger(chain, ledger_sales, ledger_rows=ledger_rows)
    onchain_txs = {normalize_tx(p.tx) for p in merged}
    ledger_index = ledger_tx_index(ledger_rows)
    missing = [p for p in merged if not p.in_ledger]
    orphan_ledger_txs: list[str] = []
    for tx, row in ledger_index.items():
        if row.get("settled") is False:
            continue
        if tx not in onchain_txs:
            orphan_ledger_txs.append(tx)
    return ReconcileReport(
        ledger_rows=len(ledger_rows),
        onchain_external=len(merged),
        missing_from_ledger=missing,
        ledger_without_matching_transfer=orphan_ledger_txs,
    )


def fetch_chain_strangers(
    rpc: Callable[[str, list[Any]], Any],
    *,
    usdc: str,
    pay_to: str,
    our_wallets: set[str],
    start_block: int,
    end_block: int,
) -> list[Any]:
    from scripts.sale_watch_base import fetch_transfer_logs

    logs = fetch_transfer_logs(
        rpc,
        usdc=usdc,
        pay_to=pay_to,
        start_block=start_block,
        end_block=end_block,
    )
    return strangers_from_transfer_logs(logs, our_wallets)