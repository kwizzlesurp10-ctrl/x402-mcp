"""Yes/no answers stay inside what a city report actually says."""

from fastapi.testclient import TestClient

from app.city_compliance.coverage import (
    MODE_LICENSE,
    MODE_LICENSE_AND_VIOLATIONS,
    MODE_VIOLATIONS_ONLY,
)
from app.main import app
from app.property_lookup import (
    CONDEMNED,
    LICENSED,
    OPEN_VIOLATIONS,
    answer_question,
    questions_for_city,
    questions_for_mode,
)

client = TestClient(app)


def _report(**overrides):
    base = {
        "verdict": "licensed",
        "summary": "Active license on file.",
        "product_mode": MODE_LICENSE_AND_VIOLATIONS,
        "confidence": "high",
        "source_url": "https://example.test/source",
        "data_as_of": "2026-12-01",
        "coverage_note": "License and cases.",
        "licensed": True,
        "registered": True,
        "open_violations_count": 0,
        "condemned_or_boarded": {"flagged": False},
    }
    base.update(overrides)
    return base


def test_questions_follow_the_city_mode():
    assert [q["id"] for q in questions_for_mode(MODE_LICENSE)] == [LICENSED]
    assert [q["id"] for q in questions_for_mode(MODE_VIOLATIONS_ONLY)] == [OPEN_VIOLATIONS]
    assert [q["id"] for q in questions_for_mode(MODE_LICENSE_AND_VIOLATIONS)] == [
        LICENSED,
        OPEN_VIOLATIONS,
    ]
    assert [q["id"] for q in questions_for_city("mn", MODE_LICENSE_AND_VIOLATIONS)] == [
        LICENSED,
        OPEN_VIOLATIONS,
        CONDEMNED,
    ]
    assert CONDEMNED not in {q["id"] for q in questions_for_city("nyc", MODE_LICENSE_AND_VIOLATIONS)}
    assert questions_for_mode("none") == []


def test_yes_no_and_unknown_do_not_invent_facts():
    assert answer_question(LICENSED, _report())["answer"] == "yes"
    assert answer_question(LICENSED, _report(verdict="not_licensed", licensed=False, registered=False))["answer"] == "no"
    assert answer_question(LICENSED, _report(verdict="violations_open", licensed=True))["answer"] == "yes"
    assert answer_question(OPEN_VIOLATIONS, _report(verdict="violations_open", open_violations_count=2))["answer"] == "yes"
    assert answer_question(OPEN_VIOLATIONS, _report(verdict="no_violations_found"))["answer"] == "no"
    assert answer_question(CONDEMNED, _report(condemned_or_boarded={"flagged": True}))["answer"] == "yes"
    assert answer_question(CONDEMNED, _report())["answer"] == "no"

    failed = answer_question(LICENSED, _report(verdict="lookup_failed", summary="Feed down."))
    assert failed["answer"] == "unknown"
    assert "Feed down" in failed["because"]

    ambiguous = answer_question(
        LICENSED,
        _report(verdict="unknown", licensed=True, summary="Match was ambiguous."),
    )
    assert ambiguous["answer"] == "unknown"

    missing = answer_question(CONDEMNED, _report(condemned_or_boarded=None))
    assert missing["answer"] == "unknown"

    wrong_mode = answer_question(LICENSED, _report(product_mode=MODE_VIOLATIONS_ONLY, verdict="no_violations_found"))
    assert wrong_mode["answer"] == "unknown"


def test_unknown_question_is_rejected():
    try:
        answer_question("is_it_haunted", _report())
    except ValueError as exc:
        assert "unknown question" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_lookup_answer_route_and_city_catalog():
    ok = client.post("/lookup/answer", json={"question": LICENSED, "report": _report()})
    assert ok.status_code == 200
    assert ok.json()["answer"] == "yes"
    bad = client.post("/lookup/answer", json={"question": "nope", "report": {}})
    assert bad.status_code == 400
    cities = client.get("/us/cities")
    assert cities.status_code == 200
    rows = cities.json()["cities"]
    assert rows
    for row in rows:
        assert "questions" in row
        assert row["questions"], row["code"]
    mn = next(row for row in rows if row["code"] == "mn")
    assert {LICENSED, OPEN_VIOLATIONS, CONDEMNED} <= {q["id"] for q in mn["questions"]}
    nyc = next(row for row in rows if row["code"] == "nyc")
    assert CONDEMNED not in {q["id"] for q in nyc["questions"]}
