"""Persist the last chain scan head so each sale-watch run stays small."""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_CURSOR_FILE = ".sale_watch_last_block.json"


def cursor_path() -> Path:
    raw = os.environ.get("SALE_WATCH_CURSOR_FILE", DEFAULT_CURSOR_FILE).strip()
    return Path(raw)


def read_cursor() -> int | None:
    path = cursor_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    value = data.get("last_block")
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def write_cursor(last_block: int) -> None:
    path = cursor_path()
    path.write_text(
        json.dumps({"last_block": int(last_block)}, indent=2) + "\n",
        encoding="utf-8",
    )


def block_timestamp(
    rpc: object,
    block_number: int,
) -> int:
    result = rpc("eth_getBlockByNumber", [hex(block_number), False])  # type: ignore[operator]
    return int(result["timestamp"], 16)


def start_block_for_lookback(
    rpc: object,
    *,
    latest: int,
    lookback_hours: float,
) -> int:
    """Binary-search the earliest block whose timestamp is within lookback_hours."""
    if lookback_hours <= 0:
        return latest
    latest_ts = block_timestamp(rpc, latest)
    target_ts = latest_ts - int(lookback_hours * 3600)
    # Upper bound: do not scan more than 2× the naive block estimate.
    from scripts.payto_shared import blocks_for_hours

    lo = max(0, latest - blocks_for_hours(lookback_hours * 2))
    hi = latest
    while lo < hi:
        mid = (lo + hi) // 2
        if block_timestamp(rpc, mid) < target_ts:
            lo = mid + 1
        else:
            hi = mid
    return lo


def resolve_scan_range(
    rpc: object,
    *,
    latest: int,
    lookback_hours: float,
    overlap_hours: float = 2.0,
) -> tuple[int, int, str]:
    """Return (start_block, end_block, mode) for this run."""
    from scripts.payto_shared import blocks_for_hours

    cursor = read_cursor()
    overlap_blocks = blocks_for_hours(overlap_hours)
    if cursor is not None and cursor <= latest:
        start = max(0, min(cursor, latest) - overlap_blocks)
        return start, latest, "incremental"
    start = start_block_for_lookback(rpc, latest=latest, lookback_hours=lookback_hours)
    max_blocks = int(os.environ.get("SALE_WATCH_BOOTSTRAP_MAX_BLOCKS", "3500000"))
    if max_blocks > 0:
        start = max(start, max(0, latest - max_blocks))
    return start, latest, "bootstrap"