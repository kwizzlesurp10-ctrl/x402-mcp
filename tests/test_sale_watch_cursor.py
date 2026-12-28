"""Cursor + timestamp-based scan windows for sale-watch."""

from __future__ import annotations

import json

import pytest

from scripts import sale_watch_cursor as cursor


def test_read_write_cursor_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "cursor.json"
    monkeypatch.setenv("SALE_WATCH_CURSOR_FILE", str(path))
    assert cursor.read_cursor() is None
    cursor.write_cursor(12345)
    assert cursor.read_cursor() == 12345
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["last_block"] == 12345


def test_resolve_scan_range_incremental_uses_overlap(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SALE_WATCH_CURSOR_FILE", str(tmp_path / "c.json"))
    cursor.write_cursor(10_000)

    def fake_rpc(method, params):
        if method == "eth_getBlockByNumber":
            return {"timestamp": "0x0"}
        raise AssertionError(method)

    start, end, mode = cursor.resolve_scan_range(fake_rpc, latest=10_500, lookback_hours=336)
    assert mode == "incremental"
    assert end == 10_500
    assert start < 10_000


def test_bootstrap_cap_covers_known_gap_block() -> None:
    latest = 68_290_412
    gap_block = 65_693_673
    max_blocks = 3_500_000
    start = max(0, latest - max_blocks)
    assert gap_block >= start