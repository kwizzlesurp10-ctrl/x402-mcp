"""Kansas City, MO — open exterior building violations."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.city_compliance import outcome_copy
from app.city_compliance.models import CitySpec, base_report
from app.city_compliance.socrata import address_like_clause, soda_get, source_url
from app.city_compliance.tasks import settle_fetch_tasks

PORTAL = "https://data.kcmo.org"
RESOURCE = "w5nm-8qv8"  # Open violations - exterior building issues

SPEC = CitySpec(
    code="kc",
    name="Kansas City",
    state="MO",
    service_name="KC Exterior Building Violations",
    tags=("kansascity", "violations", "housing", "property", "code"),
    description=outcome_copy.paid_route_description(code="kc", name="Kansas City"),
    sample_address="12100 E 61st Ter",
    sample_note=(
        "Free fixed-address sample of Kansas City open exterior building "
        "violations. Any other KC address requires payment."
    ),
    sources_label="City of Kansas City Open Data — Open exterior building violations",
)

_CACHE_TTL = 900
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _is_violation_resolved(row: dict[str, Any]) -> bool:
    status = str(row.get("vio_status") or "").strip().lower()
    resolved = str(row.get("date_resolved") or "").strip()
    return status == "in compliance" and bool(resolved)


async def check_property(address: str) -> dict[str, Any]:
    key = address.strip().upper()
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] <= _CACHE_TTL:
        return hit[1]

    task_strict = asyncio.create_task(soda_get(
        PORTAL,
        RESOURCE,
        where=address_like_clause("street_address", address),
        limit=40,
    ))
    task_fallback = asyncio.create_task(soda_get(
        PORTAL,
        RESOURCE,
        where=address_like_clause("full_address", address),
        limit=40,
    ))
    try:
        rows = await task_strict
        if not rows:
            rows = await task_fallback
        ordered_rows = [
            r for r in rows if not _is_violation_resolved(r)
        ] + [
            r for r in rows if _is_violation_resolved(r)
        ]
        recent_rows = ordered_rows[:25]
        recent = [
            {
                "violation_id": r.get("violationid"),
                "case_number": r.get("casenumber"),
                "case_status": r.get("case_status"),
                "street_address": r.get("street_address") or r.get("full_address"),
                "postal_code": r.get("postalcode"),
                "chapter": r.get("chapter"),
                "ordinance": r.get("ordinance"),
                "description": r.get("description"),
                "vio_status": r.get("vio_status"),
                "corrective_action": r.get("correctiveaction"),
                "date_to_comply": r.get("date_to_comply"),
                "date_resolved": r.get("date_resolved"),
            }
            for r in recent_rows
        ]
        open_count = sum(1 for r in recent_rows if not _is_violation_resolved(r))
        if open_count > 0:
            verdict = "violations_open"
        elif rows:
            verdict = "violations_closed_only"
        else:
            verdict = "no_open_violations"
        report = base_report(
            city=SPEC,
            address=address,
            compliance_verdict=verdict,
            registrations=[],
            violations={"total": len(rows), "recent": recent, "open_count": open_count},
            sources=[source_url(PORTAL, RESOURCE)],
            extra={"product_scope": "open_exterior_building_violations"},
        )
        _cache[key] = (time.monotonic(), report)
        return report
    finally:
        await asyncio.shield(settle_fetch_tasks(task_strict, task_fallback))


def discovery_output_example() -> dict[str, Any]:
    return {
        "city": "kc",
        "city_name": "Kansas City",
        "state": "MO",
        "address_queried": SPEC.sample_address,
        "compliance_verdict": "violations_open",
        "registered": False,
        "registrations": [],
        "violation_cases": {
            "total": 1,
            "open_count": 1,
            "recent": [
                {
                    "case_number": "NPD-2025-03707",
                    "case_status": "Court Case Pending",
                    "ordinance": "56-136",
                }
            ],
        },
    }
