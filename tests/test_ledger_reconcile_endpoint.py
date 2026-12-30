"""GET /ledger/reconcile returns structured gap report."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


def test_ledger_reconcile_endpoint() -> None:
    sample = {
        "ledger_rows": 10,
        "onchain_external": 12,
        "missing_from_ledger": [
            {
                "tx": "0x0f1fcff017c85b0f8ca5fe78823d7fdc204af2b550976591e10d78ffc3e85efd",
                "amount_usdc": 0.005,
                "source_service": "alpha-sentinel-mcp.vercel.app",
                "in_ledger": False,
            }
        ],
        "ledger_without_matching_transfer": [],
        "chain_scan_ok": True,
    }
    with patch("app.ledger_reconcile.build_reconcile_report", return_value=sample):
        client = TestClient(app)
        resp = client.get("/ledger/reconcile?lookback_hours=168")
    assert resp.status_code == 200
    body = resp.json()
    assert body["missing_from_ledger"][0]["tx"].startswith("0x0f1fcf")