"""Yes/no questions a city property report can actually answer.

The paid city check stays the source of the facts. This module only
classifies a report the caller already has. Unknown stays unknown —
a missing feed, a failed lookup, or an ambiguous match is not a no.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.city_compliance.coverage import (
    MODE_LICENSE,
    MODE_LICENSE_AND_VIOLATIONS,
    MODE_VIOLATIONS_ONLY,
)

LICENSED = "licensed"
OPEN_VIOLATIONS = "open_violations"
CONDEMNED = "condemned"

_LICENSE_MODES = frozenset({MODE_LICENSE, MODE_LICENSE_AND_VIOLATIONS})
_VIOLATION_MODES = frozenset({MODE_VIOLATIONS_ONLY, MODE_LICENSE_AND_VIOLATIONS})
_BLOCKING_VERDICTS = frozenset({"lookup_failed", "not_assessed"})

_PROMPTS: dict[str, str] = {
    LICENSED: "Is this address on an active rental or short-term license?",
    OPEN_VIOLATIONS: "Are there open code-enforcement cases at this address?",
    CONDEMNED: "Is this property flagged condemned or boarded?",
}


class LookupAnswerIn(BaseModel):
    question: str = Field(min_length=1, max_length=40)
    report: dict[str, Any]


def questions_for_mode(mode: str) -> list[dict[str, str]]:
    """Questions this product mode can answer. Empty when it cannot."""
    ids: list[str] = []
    if mode in _LICENSE_MODES:
        ids.append(LICENSED)
    if mode in _VIOLATION_MODES:
        ids.append(OPEN_VIOLATIONS)
    return [{"id": qid, "prompt": _PROMPTS[qid]} for qid in ids]


def questions_for_city(code: str, mode: str) -> list[dict[str, str]]:
    """Mode questions, plus condemned only where a city fills that flag."""
    questions = questions_for_mode(mode)
    if str(code or "").strip().lower() == "mn" and mode == MODE_LICENSE_AND_VIOLATIONS:
        questions = questions + [{"id": CONDEMNED, "prompt": _PROMPTS[CONDEMNED]}]
    return questions


def answer_question(question: str, report: dict[str, Any]) -> dict[str, Any]:
    """Return yes, no, or unknown for one question. Never invents a fact."""
    qid = (question or "").strip()
    if qid not in _PROMPTS:
        raise ValueError(f"unknown question: {qid}")
    if not isinstance(report, dict):
        raise ValueError("report must be an object")

    verdict = str(report.get("verdict") or "")
    summary = str(report.get("summary") or "").strip()
    mode = str(report.get("product_mode") or "")

    if verdict in _BLOCKING_VERDICTS or verdict == "unknown":
        answer, because = "unknown", summary or "The city check did not complete."
    elif qid == LICENSED:
        answer, because = _licensed(report, mode, verdict, summary)
    elif qid == OPEN_VIOLATIONS:
        answer, because = _open_violations(report, mode, verdict, summary)
    else:
        answer, because = _condemned(report, summary)

    return {
        "question": qid,
        "prompt": _PROMPTS[qid],
        "answer": answer,
        "because": because,
        "verdict": verdict or None,
        "confidence": report.get("confidence"),
        "source_url": report.get("source_url"),
        "data_as_of": report.get("data_as_of"),
        "coverage_note": report.get("coverage_note"),
    }


def _licensed(
    report: dict[str, Any], mode: str, verdict: str, summary: str
) -> tuple[str, str]:
    if mode not in _LICENSE_MODES:
        return (
            "unknown",
            _coverage(report) or "This city check does not include a license feed.",
        )
    if verdict == "licensed":
        return "yes", summary or "The city reports an active license at this address."
    if verdict in ("not_licensed", "expired"):
        return "no", summary or "The city does not report an active license at this address."
    registered = _registration_answer(report)
    if registered == "yes":
        return "yes", summary or "The license feed matched this address."
    if registered == "no":
        return "no", summary or "The license feed has no exact match at this address."
    if registered == "unknown":
        return "unknown", summary or "The license match was ambiguous or too broad."
    return "unknown", summary or "The license feed did not produce a yes or no."


def _open_violations(
    report: dict[str, Any], mode: str, verdict: str, summary: str
) -> tuple[str, str]:
    if mode not in _VIOLATION_MODES:
        return (
            "unknown",
            _coverage(report) or "This city check does not include code-enforcement cases.",
        )
    if verdict == "violations_open":
        return "yes", summary or "The city reports open code-enforcement cases."
    if verdict == "no_violations_found":
        return "no", summary or "The city reports no open code-enforcement cases."
    count = _open_count(report)
    if count is None:
        return "unknown", summary or "This report has no open-case count."
    if count > 0:
        return "yes", summary or f"The city reports {count} open case(s)."
    return "no", summary or "The city reports zero open cases."


def _condemned(report: dict[str, Any], summary: str) -> tuple[str, str]:
    flag = report.get("condemned_or_boarded")
    if not isinstance(flag, dict) or not isinstance(flag.get("flagged"), bool):
        return "unknown", "This report has no condemned or boarded flag."
    if flag["flagged"]:
        return "yes", summary or "The city flags this property condemned or boarded."
    return "no", summary or "The city does not flag this property condemned or boarded."


def _registration_answer(report: dict[str, Any]) -> str | None:
    """Read the live bools, then an older nested registration object."""
    for key in ("licensed", "registered"):
        value = report.get(key)
        if isinstance(value, bool):
            return "yes" if value else "no"
    registered = report.get("registered")
    if not isinstance(registered, dict):
        return None
    if registered.get("ambiguous") is True or registered.get("too_broad") is True:
        return "unknown"
    if registered.get("registered") is True:
        return "yes"
    if registered.get("registered") is False and registered.get("mode") == "exact":
        return "no"
    return None


def _open_count(report: dict[str, Any]) -> int | None:
    count = report.get("open_violations_count")
    if isinstance(count, int) and not isinstance(count, bool):
        return count
    cases = report.get("violation_cases")
    if isinstance(cases, dict):
        open_cases = cases.get("open")
        if isinstance(open_cases, int) and not isinstance(open_cases, bool):
            return open_cases
    return None


def _coverage(report: dict[str, Any]) -> str:
    note = report.get("coverage_note")
    return note.strip() if isinstance(note, str) else ""
