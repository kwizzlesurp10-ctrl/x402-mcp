"""Settle speculative city-portal fetches.

Property checks start a strict query and a fallback together, then read the
fallback only when the strict query is empty. The unused task still runs.
A 302 or 503 on that task becomes "Task exception was never retrieved"
unless something reads the exception. Cache-warmer ``wait_for`` cancels the
check while those tasks are in flight; ``live_releases`` keeps the cleanup
task alive because the event loop holds tasks only by weak reference.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)

live_releases: set[asyncio.Task[None]] = set()


def _retrieve(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    # Marks a finished failure as retrieved. A second call is a no-op.
    task.exception()


async def _await_pending(pending: list[asyncio.Task[Any]]) -> None:
    await asyncio.gather(*pending, return_exceptions=True)


def _on_release_done(job: asyncio.Task[None]) -> None:
    live_releases.discard(job)
    if job.cancelled():
        return
    exc = job.exception()
    if exc is not None:
        logger.warning("city fetch cleanup failed: %s", exc)


def settle_fetch_tasks(*tasks: asyncio.Task[Any] | None) -> asyncio.Future[None]:
    """Retrieve or cancel each task. Safe to await from a cancelled check."""
    pending: list[asyncio.Task[Any]] = []
    for task in tasks:
        if task is None:
            continue
        if task.done():
            _retrieve(task)
        else:
            task.cancel()
            pending.append(task)
    if not pending:
        done: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        done.set_result(None)
        return done
    job = asyncio.create_task(_await_pending(pending), name="city-fetch-release")
    live_releases.add(job)
    job.add_done_callback(_on_release_done)
    return job
