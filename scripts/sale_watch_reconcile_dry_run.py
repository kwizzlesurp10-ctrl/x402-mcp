#!/usr/bin/env python3
"""Dry-run sale-watch against live Base RPC (read-only, no GitHub issues)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT))

os.environ.setdefault("SALE_WATCH_DRY_RUN", "1")
os.environ.setdefault("CHAIN_LOOKBACK_HOURS", "336")
os.environ.setdefault(
    "PAY_TO", "0x0d25A44f74868eCE53B305C97139CF4B62963410"
)
os.environ.setdefault(
    "USDC", "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
)
os.environ.setdefault("OUR_WALLETS", "0x67ffc9b439ae24b0f7c7ca837c4adfafa06f9d38")
os.environ.setdefault("GH_REPO", "kwizzlesurp10-ctrl/x402-mcp")

from scripts import sale_watch_run

if __name__ == "__main__":
    raise SystemExit(sale_watch_run.main())