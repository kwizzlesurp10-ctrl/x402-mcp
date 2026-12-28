"""Chain vs ledger reconciliation and payTo shared-payTo heuristics."""

from __future__ import annotations

from scripts.ledger_chain_reconcile import reconcile_payments
from scripts.payto_shared import (
    KNOWN_GAP_TXS,
    infer_source_service,
    normalize_tx,
)
from scripts.sale_watch_detect import (
    StrangerPayment,
    external_sales_from_ledger_rows,
    strangers_from_transfer_logs,
)


TRANSFER_LOG_005 = {
    "topics": [
        "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
        "0x000000000000000000000000aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "0x0000000000000000000000000d25a44f74868ece53b305c97139cf4b62963410",
    ],
    "data": "0x0000000000000000000000000000000000000000000000000000000000001388",
    "transactionHash": "0x0f1fcff017c85b0f8ca5fe78823d7fdc204af2b550976591e10d78ffc3e85efd",
    "blockNumber": "0x3e9c3c9",
}


TRANSFER_LOG_01 = {
    "topics": [
        "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
        "0x000000000000000000000000bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        "0x0000000000000000000000000d25a44f74868ece53b305c97139cf4b62963410",
    ],
    "data": "0x0000000000000000000000000000000000000000000000000000000000002710",
    "transactionHash": "0x30e08446a6cae325c56de9923a9a4ebb3ac92534d7c76df059b21b887e6ac11a",
    "blockNumber": "0x3f8f85a",
}


def test_infer_source_service_alpha_sentinel_amount() -> None:
    assert infer_source_service(0.005) == "alpha-sentinel-mcp.vercel.app"
    assert infer_source_service(0.01, product_id="mn-property-check") == (
        "x402-mcp.onrender.com"
    )


def test_reconcile_flags_known_gap_txs_missing_from_ledger() -> None:
    ours = {"0x67ffc9b439ae24b0f7c7ca837c4adfafa06f9d38"}
    chain = strangers_from_transfer_logs(
        [TRANSFER_LOG_005, TRANSFER_LOG_01], ours
    )
    ledger_rows = [
        {
            "ts": "2026-12-01T00:00:00+00:00",
            "settled": True,
            "is_operator_settle": False,
            "payer": "0x79f896ff38691931fc2494610c106ad755e6f758",
            "tx": "0xd83d4696e5ffadbb85e97173d13b7596690cddd57795724a084dfc0232ebcaa5",
            "amount_usdc": 0.01,
            "product_id": "mn-property-check",
        }
    ]
    ledger_sales = external_sales_from_ledger_rows(ledger_rows, ours)
    report = reconcile_payments(chain, ledger_sales, ledger_rows)
    missing = {normalize_tx(p.tx) for p in report.missing_from_ledger}
    assert KNOWN_GAP_TXS <= missing


def test_duplicate_ledger_tx_skipped_on_write(monkeypatch) -> None:
    import fakeredis

    from app import ledger_store
    from app.config import settings
    from app.swarm import ledger_writer

    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(ledger_store, "ledger_store", ledger_store.RedisLedgerStore(fake))
    monkeypatch.setattr(settings, "x402_default_network", "eip155:8453")
    monkeypatch.setattr(
        ledger_writer,
        "invalidate_ledger_cache",
        lambda *_a, **_k: None,
        raising=False,
    )

    tx = "0x" + "ab" * 32
    first = ledger_writer.record_revenue(
        agent_id="test",
        amount_usdc=0.01,
        network="eip155:8453",
        product_id="p",
        tx=tx,
        payer="0x7e571e959cc7c75ccdd2eac24f8775ea2eaa2f09",
    )
    second = ledger_writer.record_revenue(
        agent_id="test",
        amount_usdc=0.01,
        network="eip155:8453",
        product_id="p",
        tx=tx,
        payer="0x7e571e959cc7c75ccdd2eac24f8775ea2eaa2f09",
    )
    assert first.get("duplicate_skipped") is not True
    assert second.get("duplicate_skipped") is True
    rows = ledger_store.ledger_store.read("revenue", limit=None)
    assert sum(1 for r in rows if r.get("tx") == tx) == 1