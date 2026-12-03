"""Sibling city fetches must not leave an unretrieved task exception."""

from __future__ import annotations

import asyncio
import gc
from typing import Any

import pytest

from app.city_compliance.cities import bos, chi, kc, lax, nyc
from app.city_compliance import tasks as fetch_tasks

_LEAK_MARKERS = ("never retrieved", "destroyed but it is pending")


@pytest.fixture
async def loop_errors():
    loop = asyncio.get_running_loop()
    captured: list[dict[str, Any]] = []
    previous = loop.get_exception_handler()

    def _handler(running_loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        captured.append(context)
        if previous is not None:
            previous(running_loop, context)

    loop.set_exception_handler(_handler)
    try:
        yield captured
    finally:
        loop.set_exception_handler(previous)


@pytest.fixture(autouse=True)
def _clear_city_caches() -> None:
    for module in (bos, chi, kc, lax, nyc):
        module._cache.clear()


def _leaks(captured: list[dict[str, Any]]) -> list[str]:
    gc.collect()
    return [
        str(context.get("message", ""))
        for context in captured
        if any(marker in str(context.get("message", "")) for marker in _LEAK_MARKERS)
    ]


async def _drain_releases() -> None:
    for _ in range(100):
        if not fetch_tasks.live_releases:
            break
        await asyncio.sleep(0.01)
    else:
        raise AssertionError(f"release tasks still live: {fetch_tasks.live_releases}")
    await asyncio.sleep(0)
    gc.collect()


async def test_strict_rows_retrieve_a_finished_fallback_failure(loop_errors) -> None:
    async def fake_search(portal, resource_id, *, filters=None, q=None, limit=40, **kwargs):
        if filters is not None:
            return [
                {
                    "violation_stno": "302",
                    "violation_street": "Sumner",
                    "status": "Open",
                    "case_no": "V1",
                }
            ]
        raise RuntimeError("ckan 302")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(bos, "datastore_search", fake_search)
    try:
        report = await bos.check_property("302 Sumner ST East Boston")
    finally:
        monkeypatch.undo()

    assert report["compliance_verdict"] == "violations_open"
    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_strict_rows_cancel_an_in_flight_fallback_failure(loop_errors) -> None:
    async def fake_search(portal, resource_id, *, filters=None, q=None, limit=40, **kwargs):
        if filters is not None:
            return [
                {
                    "violation_stno": "302",
                    "violation_street": "Sumner",
                    "status": "Closed",
                    "case_no": "V1",
                }
            ]
        await asyncio.sleep(30)
        raise RuntimeError("ckan 302")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(bos, "datastore_search", fake_search)
    try:
        report = await bos.check_property("18 Sumner ST East Boston")
    finally:
        monkeypatch.undo()

    assert report["compliance_verdict"] == "violations_closed_only"
    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_strict_error_propagates_and_fallback_failure_is_retrieved(loop_errors) -> None:
    async def fake_search(portal, resource_id, *, filters=None, q=None, limit=40, **kwargs):
        if filters is not None:
            raise RuntimeError("strict down")
        raise RuntimeError("ckan 302")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(bos, "datastore_search", fake_search)
    try:
        with pytest.raises(RuntimeError, match="strict down"):
            await bos.check_property("19 Sumner ST East Boston")
    finally:
        monkeypatch.undo()

    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_empty_strict_still_uses_fallback_rows(loop_errors) -> None:
    async def fake_search(portal, resource_id, *, filters=None, q=None, limit=40, **kwargs):
        if filters is not None:
            return []
        return [
            {
                "violation_stno": "21",
                "violation_street": "Sumner",
                "status": "Closed",
                "case_no": "V9",
            }
        ]

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(bos, "datastore_search", fake_search)
    try:
        report = await bos.check_property("21 Sumner ST East Boston")
    finally:
        monkeypatch.undo()

    assert report["compliance_verdict"] == "violations_closed_only"
    assert report["violation_cases"]["recent"][0]["case_no"] == "V9"
    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_wait_for_timeout_settles_both_boston_fetches(loop_errors) -> None:
    started = asyncio.Event()

    async def fake_search(portal, resource_id, *, filters=None, q=None, limit=40, **kwargs):
        started.set()
        await asyncio.sleep(30)
        return []

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(bos, "datastore_search", fake_search)
    try:
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(bos.check_property("44 Sumner ST East Boston"), timeout=0.2)
        await started.wait()
    finally:
        monkeypatch.undo()

    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_nyc_registration_hit_does_not_leak_sibling_failures(loop_errors) -> None:
    async def fake_soda(base, resource, *, where=None, order=None, limit=20, **kwargs):
        if resource == nyc.REG_ID and where and "boro" in where:
            return [
                {
                    "buildingid": "99",
                    "registrationid": "1",
                    "boro": "BROOKLYN",
                    "housenumber": "787",
                    "streetname": "EAST 56 STREET",
                }
            ]
        if resource == nyc.VIOL_ID and where and "buildingid in" in where:
            return []
        await asyncio.sleep(30)
        raise RuntimeError("soda 503")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(nyc, "soda_get", fake_soda)
    try:
        report = await nyc.check_property("787 EAST 56 STREET BROOKLYN")
    finally:
        monkeypatch.undo()

    assert report["compliance_verdict"] == "registered_clean"
    await _drain_releases()
    assert _leaks(loop_errors) == []


async def test_nyc_registration_error_propagates_without_leaking_siblings(loop_errors) -> None:
    async def fake_soda(base, resource, *, where=None, order=None, limit=20, **kwargs):
        if resource == nyc.REG_ID and where and "boro" in where:
            raise RuntimeError("regs 503")
        raise RuntimeError("sibling 503")

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(nyc, "soda_get", fake_soda)
    try:
        with pytest.raises(RuntimeError, match="regs 503"):
            await nyc.check_property("788 EAST 56 STREET BROOKLYN")
    finally:
        monkeypatch.undo()

    await _drain_releases()
    assert _leaks(loop_errors) == []


@pytest.mark.parametrize(
    ("module", "address", "fallback_marker", "row"),
    [
        (
            chi,
            "7840 S WESTERN AVE",
            "violation_location",
            {"id": "1", "violation_status": "OPEN", "address": "7840 S WESTERN AVE"},
        ),
        (
            kc,
            "12100 E 61st Ter",
            "full_address",
            {"violationid": "1", "casenumber": "NPD-1", "street_address": "12100 E 61st Ter"},
        ),
        (
            lax,
            "1015 S LA BREA AVE",
            "predir",
            {"apno": "119009", "stat": "O", "stno": "1015", "stname": "LA BREA"},
        ),
    ],
)
async def test_socrata_pair_keeps_strict_result_when_fallback_fails(
    module, address, fallback_marker, row, loop_errors
) -> None:
    async def fake_soda(base, resource, *, where=None, order=None, limit=40, **kwargs):
        if where and fallback_marker in where and module is not lax:
            raise RuntimeError("fallback down")
        if module is lax and where and "predir" not in where:
            await asyncio.sleep(30)
            raise RuntimeError("fallback down")
        return [row]

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(module, "soda_get", fake_soda)
    try:
        report = await module.check_property(address)
    finally:
        monkeypatch.undo()

    assert report["violation_cases"]["recent"]
    await _drain_releases()
    assert _leaks(loop_errors) == []
