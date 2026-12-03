"""Kansas City exterior building violations open_count and verdict regression tests."""

from __future__ import annotations

from typing import Any

import pytest

from app.city_compliance import decision
from app.city_compliance.cities import kc
from app.city_compliance.decision import (
    VERDICT_NO_VIOLATIONS_FOUND,
    VERDICT_VIOLATIONS_OPEN,
)


@pytest.fixture(autouse=True)
def _clear_kc_cache() -> None:
    kc._cache.clear()


def _mock_kc_soda(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]]) -> None:
    async def fake_soda(
        portal: str,
        resource: str,
        *,
        where: str | None = None,
        order: str | None = None,
        limit: int = 40,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        if where and "street_address" in where:
            return rows
        return []

    monkeypatch.setattr(kc, "soda_get", fake_soda)


def _row(
    violation_id: str,
    *,
    vio_status: str | None = "Open",
    date_resolved: str | None = None,
    case_status: str = "Court Case Pending",
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "violationid": violation_id,
        "casenumber": f"NPD-2025-{violation_id}",
        "case_status": case_status,
        "street_address": "12100 E 61ST TER",
        "postalcode": "64133",
        "chapter": "56",
        "ordinance": "56-136",
        "description": "Exterior maintenance",
    }
    if vio_status is not None:
        row["vio_status"] = vio_status
    if date_resolved is not None:
        row["date_resolved"] = date_resolved
    return row


@pytest.mark.asyncio
async def test_kc_mixed_open_and_resolved_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [
        _row("101", vio_status="In Compliance", date_resolved="2025-10-01T00:00:00.000"),
        _row("102", vio_status="Open", date_resolved=None),
    ]
    _mock_kc_soda(monkeypatch, rows)

    report = await kc.check_property("12100 E 61st Ter")
    viol = report["violation_cases"]

    assert viol["total"] == 2
    assert viol["open_count"] == 1
    assert len(viol["recent"]) == 2
    assert viol["recent"][0]["violation_id"] == "102"
    assert report["compliance_verdict"] == "violations_open"

    enriched = decision.enrich_decision(report)
    assert enriched["verdict"] == VERDICT_VIOLATIONS_OPEN
    assert enriched["open_violations_count"] == 1


@pytest.mark.asyncio
async def test_kc_all_resolved_rows_yield_violations_closed_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        _row("201", vio_status="In Compliance", date_resolved="2025-09-12T00:00:00.000"),
        _row("202", vio_status=" in compliance ", date_resolved="2025-09-14"),
    ]
    _mock_kc_soda(monkeypatch, rows)

    report = await kc.check_property("12100 E 61st Ter")
    viol = report["violation_cases"]

    assert viol["total"] == 2
    assert viol["open_count"] == 0
    assert report["compliance_verdict"] == "violations_closed_only"

    enriched = decision.enrich_decision(report)
    assert enriched["verdict"] == VERDICT_NO_VIOLATIONS_FOUND
    assert enriched["open_violations_count"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("date_resolved", [None, "", "   "])
async def test_kc_in_compliance_without_date_resolved_counts_as_open(
    monkeypatch: pytest.MonkeyPatch,
    date_resolved: str | None,
) -> None:
    rows = [_row("301", vio_status="In Compliance", date_resolved=date_resolved)]
    _mock_kc_soda(monkeypatch, rows)

    report = await kc.check_property("12100 E 61st Ter")
    viol = report["violation_cases"]

    assert viol["total"] == 1
    assert viol["open_count"] >= 1
    assert viol["open_count"] == 1
    assert report["compliance_verdict"] == "violations_open"


@pytest.mark.asyncio
async def test_kc_open_row_after_25_resolved_rows_surfaces_in_recent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        _row(str(i), vio_status="In Compliance", date_resolved="2025-08-01T00:00:00.000")
        for i in range(1, 28)
    ]
    rows.append(_row("999", vio_status="Open", date_resolved=None))
    _mock_kc_soda(monkeypatch, rows)

    report = await kc.check_property("12100 E 61st Ter")
    viol = report["violation_cases"]

    assert viol["total"] == 28
    assert len(viol["recent"]) == 25
    assert viol["recent"][0]["violation_id"] == "999"
    assert viol["open_count"] == 1
    assert report["compliance_verdict"] == "violations_open"


@pytest.mark.asyncio
async def test_kc_empty_rows_yield_no_open_violations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_kc_soda(monkeypatch, [])

    report = await kc.check_property("12100 E 61st Ter")
    viol = report["violation_cases"]

    assert viol["total"] == 0
    assert viol["open_count"] == 0
    assert viol["recent"] == []
    assert report["compliance_verdict"] == "no_open_violations"
