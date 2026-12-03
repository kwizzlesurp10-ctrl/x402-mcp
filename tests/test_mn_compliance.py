"""MN property-check paid resource — 402 gate, payment flow, data composition."""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import mn_compliance
from app.city_compliance import registry
from app.config import settings
from app.main import app

client = TestClient(app)

TEST_PAY_TO = "0xTestPayTo00000000000000000000000000000002"


def test_seller_unconfigured_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "x402_pay_to_address", None)
    response = client.get("/mn/property-check", params={"address": "1700 Penn Ave N"})
    assert response.status_code == 503
    assert response.json()["error"] == "seller_not_configured"


def test_an_unpaid_request_gets_the_challenge_before_any_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unpaid always means 402 — discovery crawlers probe with no parameters."""
    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)

    for params in ({"address": "   "}, {}):
        response = client.get("/mn/property-check", params=params)
        assert response.status_code == 402, params
        assert response.headers.get("PAYMENT-REQUIRED")
        body = response.json()
        assert body["error"] == "payment_required"
        assert body.get("input_hint")


def test_a_paid_request_with_a_blank_address_is_rejected_before_it_is_charged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validate-then-charge is the property that survived the reorder."""
    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)

    async def must_not_settle(signature: str, payment_required: str) -> dict:
        raise AssertionError("settlement attempted for an invalid address")

    monkeypatch.setattr(mn_compliance, "verify_payment", must_not_settle)
    monkeypatch.setattr(mn_compliance, "settle_payment", must_not_settle)

    response = client.get(
        "/mn/property-check",
        params={"address": "   "},
        headers={"PAYMENT-SIGNATURE": "sig-abc"},
    )
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_address"


def test_unpaid_request_returns_402_with_valid_x402_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from x402 import parse_payment_required

    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)
    response = client.get("/mn/property-check", params={"address": "1700 Penn Ave N"})

    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_required"
    # Free sample pointer helps conversion without changing the cached challenge.
    assert body["sample_url"].endswith("/mn/property-check/sample")
    assert "sample" in body["how_to_pay"].lower()

    header = response.headers["PAYMENT-REQUIRED"]
    wire = json.loads(base64.b64decode(header))
    parsed = parse_payment_required(wire)
    assert wire["x402Version"] == 2
    assert parsed.accepts, "must offer at least one payment option"
    option = parsed.accepts[0]
    assert option.pay_to == TEST_PAY_TO
    assert option.amount == "10000"  # $0.01 USDC in atomic units
    assert option.network == settings.x402_default_network


def test_free_sample_returns_live_report_without_payment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Freemium preview: fixed address only, never charges, never records demand."""
    from app import demand

    before = demand.challenges().get("mn-property-check", 0)

    async def fake_report(address: str) -> dict:
        assert address == mn_compliance.SAMPLE_ADDRESS
        return {
            "address_queried": address,
            "compliance_verdict": "licensed_with_violations",
            "licensed": True,
        }

    monkeypatch.setattr(mn_compliance, "check_property", fake_report)
    response = client.get("/mn/property-check/sample")

    assert response.status_code == 200
    body = response.json()
    assert body["sample"] is True
    assert body["sample_address"] == mn_compliance.SAMPLE_ADDRESS
    assert body["report"]["compliance_verdict"] == "licensed_with_violations"
    assert body["paid_endpoint"].endswith("/mn/property-check")
    assert body["price"] == settings.mn_property_check_price
    # Sample must not inflate the paid funnel counter.
    assert demand.challenges().get("mn-property-check", 0) == before


def test_402_header_carries_bazaar_discovery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The challenge must be catalogable: resource info + bazaar extension."""
    from x402 import parse_payment_required
    from x402.extensions.bazaar import validate_discovery_extension

    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)
    response = client.get("/mn/property-check", params={"address": "1700 Penn Ave N"})
    assert response.status_code == 402

    wire = json.loads(base64.b64decode(response.headers["PAYMENT-REQUIRED"]))
    parsed = parse_payment_required(wire)

    assert parsed.resource is not None
    assert parsed.resource.url == f"{settings.public_base_url}/mn/property-check"
    assert parsed.resource.mime_type == "application/json"
    assert parsed.resource.description == mn_compliance.RESOURCE_DESCRIPTION
    # Per-resource packaging: not the storefront defaults (base,intelligence).
    assert parsed.resource.service_name == mn_compliance.SERVICE_NAME
    assert list(parsed.resource.tags or []) == list(mn_compliance.SERVICE_TAGS)

    assert parsed.extensions and "bazaar" in parsed.extensions
    bazaar = parsed.extensions["bazaar"]
    assert bazaar["info"]["input"]["method"] == "GET"
    assert bazaar["info"]["input"]["queryParams"] == {"address": "1700 Penn Ave N"}
    example = bazaar["info"]["output"]["example"]
    assert example["licensed"] is True
    assert example["compliance_verdict"] == "licensed_with_violations"
    assert example["rental_licenses"][0]["license_number"] == "LIC394217"
    assert example["rental_licenses"][0]["apn"] == "1602924320087"
    assert example["match"]["mode"] == "exact"
    assert example["violation_cases"]["open"] == 0

    # The facilitator validates info against the extension's own schema
    # before cataloging; a failure here means the product stays invisible.
    validation = validate_discovery_extension(bazaar)
    assert validation.valid, validation.errors


def test_bazaar_discoverable_false_omits_extension(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from x402 import parse_payment_required

    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)
    monkeypatch.setattr(settings, "bazaar_discoverable", False)
    response = client.get("/mn/property-check", params={"address": "1700 Penn Ave N"})
    assert response.status_code == 402

    wire = json.loads(base64.b64decode(response.headers["PAYMENT-REQUIRED"]))
    parsed = parse_payment_required(wire)
    assert parsed.extensions is None
    assert parsed.resource is not None  # resource info still describes the endpoint


def test_paid_request_serves_report_with_receipt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)

    calls: list[str] = []

    async def fake_verify(signature: str, payment_required: str) -> dict:
        assert signature == "sig-abc"
        calls.append("verify")
        return {"is_valid": True, "invalid_reason": None}

    async def fake_settle(signature: str, payment_required: str) -> dict:
        calls.append("settle")
        return {
            "is_valid": True,
            "payment_settled": True,
            "settlement": {"success": True, "transaction": "0xfeed"},
            "invalid_reason": None,
            "settlement_error": None,
        }

    async def fake_report(address: str) -> dict:
        calls.append("fetch")
        return {"address_queried": address, "licensed": True}

    monkeypatch.setattr(mn_compliance, "verify_payment", fake_verify)
    monkeypatch.setattr(mn_compliance, "settle_payment", fake_settle)
    monkeypatch.setattr(registry.get_city("mn"), "check_property", fake_report)

    response = client.get(
        "/mn/property-check",
        params={"address": "1700 Penn Ave N"},
        headers={"PAYMENT-SIGNATURE": "sig-abc"},
    )
    assert response.status_code == 200
    assert response.json()["licensed"] is True
    receipt = json.loads(base64.b64decode(response.headers["PAYMENT-RESPONSE"]))
    assert receipt["success"] is True


def test_invalid_payment_returns_402(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)

    async def fake_settle(signature: str, payment_required: str) -> dict:
        return {
            "is_valid": False,
            "payment_settled": False,
            "settlement": None,
            "invalid_reason": "bad signature",
            "settlement_error": None,
        }

    monkeypatch.setattr(mn_compliance, "verify_payment", fake_settle)
    response = client.get(
        "/mn/property-check",
        params={"address": "1700 Penn Ave N"},
        headers={"PAYMENT-SIGNATURE": "nope"},
    )
    assert response.status_code == 402
    assert response.json()["error"] == "payment_invalid"


def test_malformed_signature_is_402_not_500(monkeypatch: pytest.MonkeyPatch) -> None:
    """Signed retry with un-decodable PAYMENT-SIGNATURE must not 500.

    Production (2026-08-20) returned HTTP 500 internal_error for both a dummy
    `e30=` payload and an SDK-signed pay_and_fetch, so agents never saw
    payment_invalid. Decode/verify errors stay on the 402 path.
    """
    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)
    response = client.get(
        "/mn/property-check",
        params={"address": "1700 Penn Ave N"},
        headers={"PAYMENT-SIGNATURE": "e30="},  # base64("{}")
    )
    assert response.status_code == 402
    body = response.json()
    assert body["error"] == "payment_invalid"
    assert body.get("invalid_reason")



# ---- data layer against a mock ArcGIS backend -------------------------------

_PENN_LICENSE = {
    "address": "1700 PENN AVE N",
    "apn": "1602924320087",
    "licenseNumber": "LIC394217",
    "category": "CONV",
    "tier": "Tier 1",
    "status": "Active",
    "issueDate": 1740000000000,
    "expirationDate": 1803859200000,
    "licensedUnits": 1,
    "ownerName": "EXAMPLE LLC",
    "ward": "5",
    "neighborhoodDesc": "Willard - Hay",
    "communityDesc": "Near North",
    "shortTermRental": "No",
}

_THIRD_LICENSE = {
    **_PENN_LICENSE,
    "address": "1700 3RD AVE N",
    "apn": "2102924340014",
    "licenseNumber": "LIC118903",
    "neighborhoodDesc": "Near North",
}

_NE_LICENSE = {
    **_PENN_LICENSE,
    "address": "221 13TH AVE NE",
    "apn": "0102924320001",
    "licenseNumber": "LIC-NE-1",
    "neighborhoodDesc": "Logan Park",
}

_SE_LICENSE = {
    **_PENN_LICENSE,
    "address": "221 13TH AVE SE",
    "apn": "0102924320002",
    "licenseNumber": "LIC-SE-1",
    "neighborhoodDesc": "Prospect Park",
}

_LICENSES = {"features": [{"attributes": _PENN_LICENSE}, {"attributes": _THIRD_LICENSE}]}
_NE_LICENSES = {"features": [{"attributes": _NE_LICENSE}]}
_SE_LICENSES = {"features": [{"attributes": _SE_LICENSE}]}

_VIOLATIONS = {
    "features": [
        {
            "attributes": {
                "APN": "1602924320087",
                "Display": "1700 PENN AVE N",
                "Violation_Case_Number": "RS-2025-01",
                "Case_Type": "Rental License",
                "Case_Group": "Housing",
                "Status_Violation_Case": "Closed",
                "Violation_Code": "HIS180",
                "Violation_Code_Description": "Obtain Rental License; MCO 244.1810",
                "Status_Violation": "Abate",
                "Processed_Date": 1735689600000,
                "Resolved_Date": 1738368000000,
            }
        },
        {
            "attributes": {
                "APN": "1602924320087",
                "Display": "1700 PENN AVE N",
                "Violation_Case_Number": "CE-OPEN-1",
                "Case_Type": "HIS",
                "Case_Group": "HISINSP",
                "Status_Violation_Case": "Open",
                "Violation_Code": "HIS320",
                "Violation_Code_Description": "Smoke Detectors",
                "Status_Violation": None,
                "Resolution_Code": None,
                "Processed_Date": 1738368000000,
                "Resolved_Date": None,
            }
        },
    ]
}

_UNLICENSED_VIOLATIONS = {
    "features": [
        {
            "attributes": {
                "APN": "0102824230016",
                "Display": "3201 20TH AVE S",
                "Violation_Case_Number": "CE-UNLIC-1",
                "Case_Type": "Nuisance",
                "Case_Group": "Nuisance",
                "Status_Violation_Case": "Open",
                "Violation_Code": "NUIS1",
                "Violation_Code_Description": "Initial Inspection",
                "Status_Violation": None,
                "Resolution_Code": None,
                "Processed_Date": 1735689600000,
                "Resolved_Date": None,
            }
        },
        {
            "attributes": {
                "APN": "0102824230099",
                "Display": "3201 20TH AVE SE",
                "Violation_Case_Number": "CE-UNLIC-SE",
                "Case_Type": "Nuisance",
                "Case_Group": "Nuisance",
                "Status_Violation_Case": "Open",
                "Violation_Code": "NUIS1",
                "Violation_Code_Description": "Initial Inspection",
                "Status_Violation": None,
                "Resolution_Code": None,
                "Processed_Date": 1735689600000,
                "Resolved_Date": None,
            }
        },
    ]
}

_CONDEMNED: dict = {"features": []}


class _MockArcGIS(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        parsed = urlparse(self.path)
        where = parse_qs(parsed.query).get("where", [""])[0]
        if "Active_Rental_Licenses" in parsed.path:
            if "1700" in where:
                body = _LICENSES
            elif "13TH AVE NE" in where:
                body = _NE_LICENSES
            elif "13TH AVE SE" in where:
                body = _SE_LICENSES
            else:
                body = {"features": []}
        elif "CaseViolations" in parsed.path:
            if "1602924320087" in where or "1700 PENN" in where:
                body = _VIOLATIONS
            elif "3201 20TH" in where:
                body = _UNLICENSED_VIOLATIONS
            else:
                body = {"features": []}
        elif "Condemned_by_Boarding" in parsed.path:
            body = _CONDEMNED
        else:
            body = {"error": {"code": 404, "message": "unknown dataset"}}
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture()
def mock_arcgis(monkeypatch: pytest.MonkeyPatch) -> str:
    mn_compliance._cache.clear()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockArcGIS)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "mn_data_base_url", f"http://127.0.0.1:{port}")
    mn_compliance._cache.clear()
    yield f"http://127.0.0.1:{port}"
    mn_compliance._cache.clear()
    server.shutdown()


@pytest.mark.asyncio
async def test_check_property_composes_report(mock_arcgis: str) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("1700 Penn Ave N")

    assert report["licensed"] is True
    assert report["compliance_verdict"] == "licensed_with_violations"
    assert report["match"]["mode"] == "exact"
    assert report["match"]["ambiguous"] is False
    assert report["match"]["hit_count"] == 1
    license_record = report["rental_licenses"][0]
    assert license_record["license_number"] == "LIC394217"
    assert license_record["apn"] == "1602924320087"
    assert license_record["tier"] == "Tier 1"
    assert license_record["expiration_date"] == "2027-03-01"
    cases = report["violation_cases"]
    assert cases["total"] == 2
    assert cases["open"] == 1
    assert cases["abated"] == 1
    assert cases["recent"][0]["case_number"] == "CE-OPEN-1"
    assert cases["recent"][1]["case_number"] == "RS-2025-01"
    assert cases["recent"][1]["inspection_result"] == "Abate"
    assert report["condemned_or_boarded"]["flagged"] is False
    assert "disclaimer" in report
    # owner contact details must never be served
    assert "ownerPhone" not in json.dumps(report)


@pytest.mark.asyncio
async def test_check_property_unknown_address(mock_arcgis: str) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("9999 Nowhere St")
    assert report["licensed"] is False
    assert report["compliance_verdict"] == "unlicensed"
    assert report["rental_licenses"] == []
    assert report["violation_cases"]["total"] == 0
    assert report["match"]["mode"] == "none"


@pytest.mark.asyncio
async def test_usps_abbreviations_match_the_city_row(mock_arcgis: str) -> None:
    """Live ArcGIS stores AVE/N. 'Avenue North' used to 200 as unlicensed."""
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("1700 Penn Avenue North")
    assert report["licensed"] is True
    assert report["match"]["normalized"] == "1700 PENN AVE N"
    assert report["match"]["mode"] == "exact"
    assert report["rental_licenses"][0]["license_number"] == "LIC394217"


@pytest.mark.asyncio
async def test_exact_match_does_not_mash_prefix_siblings(mock_arcgis: str) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("1700 Penn Ave N")
    assert [lic["address"] for lic in report["rental_licenses"]] == ["1700 PENN AVE N"]
    assert report["match"]["ambiguous"] is False


@pytest.mark.asyncio
async def test_house_number_only_is_flagged_ambiguous(mock_arcgis: str) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("1700")
    assert report["match"]["mode"] == "prefix"
    assert report["match"]["ambiguous"] is True
    assert report["match"]["too_broad"] is True
    assert report["match"]["hit_count"] == 2


@pytest.mark.asyncio
async def test_unlicensed_address_still_joins_violations_by_display(
    mock_arcgis: str,
) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("3201 20th Ave S")
    assert report["licensed"] is False
    assert report["compliance_verdict"] == "unlicensed"
    assert report["violation_cases"]["total"] == 1
    assert report["violation_cases"]["open"] == 1
    cases = {row["case_number"] for row in report["violation_cases"]["recent"]}
    assert cases == {"CE-UNLIC-1"}
    assert report["match"]["ambiguous"] is False
    assert report["match"]["mode"] == "none"


@pytest.mark.asyncio
async def test_unlicensed_prefix_does_not_join_directional_siblings(
    mock_arcgis: str,
) -> None:
    """LIKE '3201 20TH AVE S%' also matches SE; exact Display must win."""
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("3201 20th Ave S")
    cases = {row["case_number"] for row in report["violation_cases"]["recent"]}
    assert "CE-UNLIC-SE" not in cases
    assert cases == {"CE-UNLIC-1"}
    assert report["match"]["ambiguous"] is False


@pytest.mark.asyncio
async def test_unlicensed_prefix_fallback_reports_parcel_ambiguity(
    mock_arcgis: str,
) -> None:
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("3201 20th Ave")
    cases = {row["case_number"] for row in report["violation_cases"]["recent"]}
    assert cases == {"CE-UNLIC-1", "CE-UNLIC-SE"}
    assert report["match"]["mode"] == "prefix"
    assert report["match"]["ambiguous"] is True
    assert report["match"]["hit_count"] == 2


def test_two_licenses_on_one_apn_are_not_ambiguous() -> None:
    chosen, match = mn_compliance._select_license_matches(
        [
            {
                "address": "1700 PENN AVE N",
                "apn": "1602924320087",
                "licenseNumber": "LIC1",
            },
            {
                "address": "1700 PENN AVE N",
                "apn": "1602924320087",
                "licenseNumber": "LIC2",
            },
        ],
        normalized="1700 PENN AVE N",
        query="1700 Penn Ave N",
    )
    assert len(chosen) == 2
    assert match["mode"] == "exact"
    assert match["hit_count"] == 2
    assert match["ambiguous"] is False


def test_ambiguity_falls_back_to_normalized_address_without_apn() -> None:
    _chosen, match = mn_compliance._select_license_matches(
        [
            {"address": "1700 PENN AVE N", "apn": "", "licenseNumber": "LIC1"},
            {"address": "1700 3RD AVE N", "apn": None, "licenseNumber": "LIC2"},
        ],
        normalized="1700",
        query="1700",
    )
    assert match["mode"] == "prefix"
    assert match["ambiguous"] is True


@pytest.mark.asyncio
async def test_cache_does_not_leak_caller_query(mock_arcgis: str) -> None:
    mn_compliance._cache.clear()
    first = await mn_compliance.check_property("1700 Penn Avenue North")
    second = await mn_compliance.check_property("1700 Penn Ave N")
    assert first["address_queried"] == "1700 Penn Avenue North"
    assert first["match"]["query"] == "1700 Penn Avenue North"
    assert second["address_queried"] == "1700 Penn Ave N"
    assert second["match"]["query"] == "1700 Penn Ave N"
    assert first["rental_licenses"] == second["rental_licenses"]
    first["address_queried"] = "MUTATED"
    third = await mn_compliance.check_property("1700 Penn Ave N")
    assert third["address_queried"] == "1700 Penn Ave N"


def test_normalize_street_query_maps_usps_tokens() -> None:
    assert mn_compliance.normalize_street_query("1700 Penn Avenue North") == (
        "1700 PENN AVE N"
    )
    assert mn_compliance.normalize_street_query("1700 PENN AVE. N.") == "1700 PENN AVE N"
    assert mn_compliance.normalize_street_query("  1700 penn ave n  ") == (
        "1700 PENN AVE N"
    )
    assert mn_compliance.normalize_street_query("221 13th Ave N.E.") == (
        "221 13TH AVE NE"
    )
    assert mn_compliance.normalize_street_query("221 13th Ave S.E.") == (
        "221 13TH AVE SE"
    )
    assert mn_compliance.normalize_street_query("221 13th Ave N. E.") == (
        "221 13TH AVE NE"
    )
    assert mn_compliance.normalize_street_query("221 13th Ave N.W.") == (
        "221 13TH AVE NW"
    )
    assert mn_compliance.normalize_street_query("221 13th Ave S.W.") == (
        "221 13TH AVE SW"
    )


@pytest.mark.asyncio
async def test_dotted_quadrant_queries_match_city_rows(mock_arcgis: str) -> None:
    """N.E./S.E. used to normalize to N E / S E and 200 as unlicensed."""
    mn_compliance._cache.clear()
    northeast = await mn_compliance.check_property("221 13th Ave N.E.")
    assert northeast["licensed"] is True
    assert northeast["match"]["normalized"] == "221 13TH AVE NE"
    assert northeast["match"]["mode"] == "exact"
    assert northeast["rental_licenses"][0]["license_number"] == "LIC-NE-1"
    southeast = await mn_compliance.check_property("221 13th Ave S.E.")
    assert southeast["licensed"] is True
    assert southeast["match"]["normalized"] == "221 13TH AVE SE"
    assert southeast["match"]["mode"] == "exact"
    assert southeast["rental_licenses"][0]["license_number"] == "LIC-SE-1"


def test_discovery_example_apn_matches_the_live_sample_parcel() -> None:
    """Catalog example used a stale APN that disagreed with /sample."""
    assert (
        mn_compliance.DISCOVERY_OUTPUT_EXAMPLE["rental_licenses"][0]["apn"]
        == "1602924320087"
    )


@pytest.mark.asyncio
async def test_check_property_escapes_quotes(mock_arcgis: str) -> None:
    # An apostrophe in the address must not break the ArcGIS where clause.
    mn_compliance._cache.clear()
    report = await mn_compliance.check_property("100 O'Brien's Way")
    assert report["licensed"] is False


def test_paid_request_records_revenue_ledger_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """A settled property-check sale must land in ledger/revenue.jsonl."""
    from app import ledger_io

    monkeypatch.setattr(settings, "x402_pay_to_address", TEST_PAY_TO)
    monkeypatch.setattr(ledger_io, "LEDGER", tmp_path)

    async def fake_verify(signature: str, payment_required: str) -> dict:
        return {"is_valid": True, "invalid_reason": None}

    async def fake_settle(signature: str, payment_required: str) -> dict:
        return {
            "is_valid": True,
            "payment_settled": True,
            "settlement": {"success": True, "transaction": "0xfeed"},
            "invalid_reason": None,
            "settlement_error": None,
        }

    async def fake_report(address: str) -> dict:
        return {"address_queried": address, "licensed": True}

    monkeypatch.setattr(mn_compliance, "verify_payment", fake_verify)
    monkeypatch.setattr(mn_compliance, "settle_payment", fake_settle)
    monkeypatch.setattr(registry.get_city("mn"), "check_property", fake_report)

    response = client.get(
        "/mn/property-check",
        params={"address": "1700 Penn Ave N"},
        headers={"PAYMENT-SIGNATURE": "sig-abc"},
    )
    assert response.status_code == 200

    rows = ledger_io.read_ledger_rows("revenue")
    assert len(rows) == 1
    row = rows[0]
    assert row["product_id"] == "mn-property-check"
    assert row["amount_usdc"] == 0.01
    assert row["tx"] == "0xfeed"
    assert row["settled"] is True


def test_the_catalog_description_fits_and_carries_its_query_terms() -> None:
    """A discovery catalog indexes this string ONCE, at the settle that first
    catalogs the resource, and never revisits it. Over the CDP ceiling it is
    truncated with "..."; missing a locality or job word and the buyer whose
    query would have matched never sees it. Both failures are silent.
    """
    from app.x402_services import CDP_MAX_DESCRIPTION_CHARS

    description = mn_compliance.RESOURCE_DESCRIPTION
    assert len(description) <= CDP_MAX_DESCRIPTION_CHARS, (
        f"{len(description)} chars would be truncated to "
        f"{CDP_MAX_DESCRIPTION_CHARS} in the catalog"
    )

    lowered = description.lower()
    for term in (
        "minneapolis",      # the locality, spelled the way people write it
        "minnesota",
        "hennepin",
        "rental license",   # what is actually being looked up
        "violation",
        "condemned",
        "tenant",           # the jobs this gets hired for
        "landlord",
        "lending",
        "json",             # what a machine gets back
    ):
        assert term in lowered, f"catalog description lost the query term {term!r}"
