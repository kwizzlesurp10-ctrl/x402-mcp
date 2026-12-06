"""/llms.txt, /.well-known/x402, and A2A agent card — generated from config.

Every hand-written doc in this repo drifted (10 tools vs 16, $8.00 vs $0.05).
These are built from settings at request time, and the tests pin the property
that matters: the advertised prices ARE the config prices.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.agent_surface import curated_directory_listings, trust_ratings
from app.config import settings
from app.main import app

client = TestClient(app)


def test_well_known_x402_serves_the_live_prices() -> None:
    body = client.get("/.well-known/x402").json()

    by_name = {r["name"]: r for r in body["resource_details"]}
    assert by_name["Base tx decision"]["price"] == settings.tx_decision_price
    assert (
        by_name["Minneapolis rental compliance"]["price"]
        == settings.mn_property_check_price
    )
    assert body["challenge_header"] == "PAYMENT-REQUIRED"
    assert body["mcp"]["streamable_http"].endswith("/mcp/mcp")


def test_well_known_x402_matches_the_published_fan_out_schema() -> None:
    """x402scan's compat parser wants `version` and bare URL strings; ours
    served `x402_version` and objects, so the fallback document was
    unreadable to the one crawler it exists for."""
    body = client.get("/.well-known/x402").json()

    assert body["version"] == 1
    assert body["resources"] and all(
        isinstance(u, str) and u.startswith("http") for u in body["resources"]
    )
    detail_urls = {r["url"] for r in body["resource_details"] if r["price"] != "free"}
    assert set(body["resources"]) == detail_urls


def test_llms_txt_is_plain_text_with_live_prices() -> None:
    response = client.get("/llms.txt")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert settings.tx_decision_price in response.text
    assert "PAYMENT-SIGNATURE" in response.text
    # Free MN sample is advertised so agents can verify quality before paying.
    assert "/mn/property-check/sample" in response.text
    # Canonical Visit / Resource URLs for Gold402 / 24K / scanners.
    base = settings.public_base_url.rstrip("/")
    assert f"{base}/us/cities" in response.text
    assert f"{base}/us/sea/property-check" in response.text
    assert f"{base}/us/sea/property-check/sample" in response.text


def test_llms_txt_documents_failure_modes_not_just_the_happy_path() -> None:
    text = client.get("/llms.txt").text

    for signal in ("502", "payment_invalid", "422", "staleness", "ambiguous"):
        assert signal in text, f"missing failure-mode coverage: {signal}"


def test_the_advertised_endpoints_exist() -> None:
    """Every URL the manifest advertises must answer — no dead doors."""
    body = client.get("/.well-known/x402").json()

    for r in body["resource_details"]:
        path = r["url"].replace(settings.public_base_url.rstrip("/"), "")
        method = r.get("method", "GET")
        response = client.request(method, path)
        # Paid endpoints answer 402/422/503 unpaid; free ones 200. 404 = rot.
        assert response.status_code != 404, f"{path} advertised but missing"


def test_well_formed_unpaid_probes_get_402_not_422() -> None:
    """Catalog URLs with required params must 402 when the probe is well-formed."""
    from tests.discovery_unpaid import probe_paid_route

    body = client.get("/.well-known/x402").json()
    paid = [r for r in body["resource_details"] if r["price"] != "free"]
    assert paid, "no paid resources advertised"

    skip_paths = {"/x402/policy-check"}  # env-gated; may 404 when disabled
    for r in paid:
        path = r["url"].replace(settings.public_base_url.rstrip("/"), "")
        if path.startswith("/swarm/products/"):
            continue  # composite URLs are dynamic listings, not OpenAPI-shaped probes
        if path in skip_paths:
            continue
        method = r.get("method", "GET")
        response = probe_paid_route(client, path, method=method)
        if response.status_code == 503:
            continue
        assert response.status_code == 402, (
            f"{path} answered {response.status_code} to a well-formed unpaid {method} probe"
        )
        assert "payment-required" in {k.lower() for k in response.headers}, (
            f"{path} returned 402 with no PAYMENT-REQUIRED header"
        )


def test_agent_card_is_served_at_well_known() -> None:
    response = client.get("/.well-known/agent-card.json")
    assert response.status_code == 200
    body = response.json()
    assert body["name"]
    assert body["protocolVersion"] == "0.3.0"
    assert body["preferredTransport"] == "JSONRPC"
    assert body["capabilities"]["streaming"] is False
    assert body["capabilities"]["pushNotifications"] is False
    assert any(s["id"] == "us-cities-catalog" for s in body["skills"])
    assert any(s["id"] == "us-city-property-check" for s in body["skills"])
    # Every live city in the registry is a skill for discovery ranking.
    from app.city_compliance import registry

    for code in registry.public_codes():
        assert any(s["id"] == f"property-check-{code}" for s in body["skills"]), code
    for code in set(registry.known_codes()) - set(registry.public_codes()):
        assert not any(s["id"] == f"property-check-{code}" for s in body["skills"]), code
    # Only the real A2A endpoint is a supported interface; the catalog is a link.
    ifaces = body["supportedInterfaces"]
    assert [i["url"] for i in ifaces] == [body["url"]]
    assert ifaces[0]["protocolBinding"] == "JSONRPC"
    assert ifaces[0]["protocolVersion"] == "0.3"
    assert body["links"]["catalog"].endswith("/us/cities")
    assert body["links"]["x402"].endswith("/.well-known/x402")
    assert body["links"]["a2a"].endswith("/a2a")
    # x402 is the declared payment scheme.
    assert "x402" in body["securitySchemes"]
    assert body["securitySchemes"]["x402"]["name"] == "PAYMENT-SIGNATURE"


def test_legacy_agent_json_mirrors_agent_card() -> None:
    card = client.get("/.well-known/agent-card.json").json()
    legacy = client.get("/.well-known/agent.json").json()
    assert legacy == card


def test_agent_card_skills_track_live_city_prices() -> None:
    """Skills must not hard-code prices that diverge from config/registry."""
    from app.city_compliance import registry

    body = client.get("/.well-known/agent-card.json").json()
    by_id = {s["id"]: s for s in body["skills"]}
    for entry in registry.list_cities():
        skill = by_id[f"property-check-{entry['code']}"]
        assert entry["price"] in skill["description"]
        assert entry["paid_url"] in skill["description"]
        assert entry["sample_url"] in skill["description"]


def test_llms_txt_advertises_a2a_agent_card() -> None:
    text = client.get("/llms.txt").text
    assert "/.well-known/agent-card.json" in text
    assert "/.well-known/funding.json" in text
    assert "/.well-known/agents.json" in text
    assert "payTo" in text or "payTo (settlement)" in text


def test_agents_json_served_at_well_known() -> None:
    response = client.get("/.well-known/agents.json")
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "1.0.0"
    assert "agents" in body
    assert len(body["agents"]) >= 3
    ids = {a["id"] for a in body["agents"]}
    assert "us-rental-diligence" in ids
    assert "base-tx-decision" in ids
    assert "us-city-compliance-network" in ids
    assert "x402-mailrail-postmaster" in ids
    assert body["payment_networks"] == [settings.x402_default_network]

    assert body["settlement_address"]
    assert body["settlement_address"].lower().startswith("0x")


def test_mcp_server_card_served_at_well_known() -> None:
    response = client.get("/.well-known/mcp/server-card.json")
    assert response.status_code == 200
    body = response.json()
    assert body["serverInfo"]["name"] == "io.github.kwizzlesurp10-ctrl/x402-mcp"
    assert body["transport"]["type"] == "streamable-http"
    assert body["authentication"]["type"] == "x402"
    assert "tools" in body
    assert len(body["tools"]) >= 10
    assert body["authentication"]["pay_to"]


def test_funding_json_exposes_payto_and_bounties() -> None:
    response = client.get("/.well-known/funding.json")
    assert response.status_code == 200
    body = response.json()
    assert body["assetSymbol"] == "USDC"
    assert body["asset"].lower() == "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
    assert body["payTo"].lower().startswith("0x")
    assert body["chainId"] == 8453
    assert "BOUNTIES.md" in body["bounties"]["protocol"]
    assert "not a token" in body["legal"].lower()
    assert body["discovery"]["agentCard"].endswith("/.well-known/agent-card.json")


def test_agent_card_declares_x402_extension_and_funding() -> None:
    body = client.get("/.well-known/agent-card.json").json()
    exts = body["capabilities"].get("extensions") or []
    assert any("a2a-x402" in (e.get("uri") or "") for e in exts)
    assert body["payments"]["rails"][0]["id"] == "x402"
    assert body["funding"]["payTo"]
    assert body["funding"]["assetSymbol"] == "USDC"


def test_agent_card_declares_ap2_extension() -> None:
    body = client.get("/.well-known/agent-card.json").json()
    exts = body["capabilities"].get("extensions") or []
    assert any("ap2" in (e.get("uri") or "") for e in exts)
    assert body["capabilities"].get("stateTransitionHistory") is True


def test_well_known_x402_includes_payto() -> None:
    body = client.get("/.well-known/x402").json()
    assert body["payTo"].lower().startswith("0x")
    assert body["asset"].lower().endswith("2913")
    assert body["funding"].endswith("/.well-known/funding.json")


def test_curated_directory_listings_present_on_discovery_surfaces() -> None:
    expected = curated_directory_listings()
    trust = trust_ratings()
    assert expected[0]["name"] == "24K Labs"
    assert expected[0]["url"].endswith("/us-city-open-data-compliance-network")
    assert "24klabs.ai/badge.svg" in expected[0]["badge"]
    assert "24klabs.ai/card.svg" in expected[0]["card"]
    assert "%2F.well-known%2Fx402" in expected[0]["badge"]
    assert trust[0]["name"] == "fuchss"
    assert "x402.fuchss.app/endpoint" in trust[0]["report"]
    assert "x402.fuchss.app/badge.svg" in trust[0]["badge"]

    x402 = client.get("/.well-known/x402").json()
    assert x402["listings"] == expected
    assert x402["trust"] == trust

    card = client.get("/.well-known/agent-card.json").json()
    assert card["listings"] == expected
    assert card["links"]["listings"] == expected
    assert card["trust"] == trust
    assert card["links"]["trust"] == trust

    agents = client.get("/.well-known/agents.json").json()
    assert agents["listings"] == expected
    assert agents["trust"] == trust

    market = client.get("/.well-known/agentic-market.json").json()
    assert market["listings"] == expected
    assert market["discovery"]["listings"] == expected
    assert market["trust"] == trust
    assert market["discovery"]["trust"] == trust

    mcp_card = client.get("/.well-known/mcp/server-card.json").json()
    assert mcp_card["listings"] == expected
    assert mcp_card["trust"] == trust

    funding = client.get("/.well-known/funding.json").json()
    assert funding["discovery"]["listings"] == expected
    assert funding["discovery"]["trust"] == trust

    manifest = client.get("/.well-known/mcp").json()
    assert manifest["listings"] == expected
    assert manifest["trust"] == trust

    llms = client.get("/llms.txt").text
    assert "24klabs.ai/listing/us-city-open-data-compliance-network" in llms
    assert "24klabs.ai/badge.svg" in llms
    assert "24klabs.ai/card.svg" in llms
    assert "x402.fuchss.app/endpoint" in llms


def test_ai_plugin_json_served_at_well_known() -> None:
    response = client.get("/.well-known/ai-plugin.json")
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "v1"
    assert "name_for_model" in body
    assert "description_for_model" in body
    assert body["auth"]["type"] == "none"
    assert body["api"]["type"] == "openapi"
    assert body["contact_email"] == settings.contact_email


def test_agent_cards_dynamic_email_updates(monkeypatch: pytest.MonkeyPatch) -> None:
    custom_email = "custom-agent-ops@x402.org"
    monkeypatch.setattr(settings, "contact_email", custom_email)
    monkeypatch.setattr(settings, "mailrail_enabled", True)
    monkeypatch.setattr(settings, "mailrail_from_address", "custom-mailrail@x402.org")

    # 1. A2A Agent Card
    card_resp = client.get("/.well-known/agent-card.json")
    assert card_resp.status_code == 200
    card = card_resp.json()
    assert card["provider"]["contact"] == custom_email
    assert card["provider"]["email"] == custom_email
    assert card["provider"]["mailrail"] == "custom-mailrail@x402.org"

    # 2. AI Plugin JSON
    plugin_resp = client.get("/.well-known/ai-plugin.json")
    assert plugin_resp.status_code == 200
    assert plugin_resp.json()["contact_email"] == custom_email

    # 3. Agents Registry JSON
    agents_resp = client.get("/.well-known/agents.json")
    assert agents_resp.status_code == 200
    agents_body = agents_resp.json()
    assert agents_body["provider"]["contact_email"] == custom_email
    assert agents_body["provider"]["mailrail"] == "custom-mailrail@x402.org"

    # 4. MCP Server Card
    mcp_resp = client.get("/.well-known/mcp/server-card.json")
    assert mcp_resp.status_code == 200
    assert mcp_resp.json()["serverInfo"]["contact_email"] == custom_email

    # 5. Agentic.Market JSON
    market_resp = client.get("/.well-known/agentic-market.json")
    assert market_resp.status_code == 200
    assert market_resp.json()["provider"]["contact_email"] == custom_email
    assert market_resp.json()["provider"]["mailrail"] == "custom-mailrail@x402.org"


def test_agentic_market_json_served_at_well_known() -> None:
    response = client.get("/.well-known/agentic-market.json")
    assert response.status_code == 200
    body = response.json()
    assert body["schema_version"] == "1.0.0"
    assert body["market"] == "agentic.market"
    assert "settlement" in body
    assert body["settlement"]["protocol"] == "x402"
    assert body["settlement"]["asset"] == "USDC"
    assert len(body["services"]) >= 4
    service_ids = {s["id"] for s in body["services"]}
    assert "base-tx-decision" in service_ids
    assert "us-rental-diligence" in service_ids
    assert "us-city-compliance-network" in service_ids
    assert "x402-mailrail-postmaster" in service_ids
    city_net = next(s for s in body["services"] if s["id"] == "us-city-compliance-network")
    assert "bna" in city_net.get("jurisdictions", [])
    diligence = next(s for s in body["services"] if s["id"] == "us-rental-diligence")
    assert diligence["url"].endswith("/tasks/us-rental-diligence")
    assert "swarm" in body
    assert len(body["swarm"]["agents"]) == 7


def test_cross_linking_to_agentic_market() -> None:
    # Check well_known_x402
    x402_body = client.get("/.well-known/x402").json()
    assert x402_body["agentic_market"].endswith("/.well-known/agentic-market.json")

    # Check agents.json
    agents_body = client.get("/.well-known/agents.json").json()
    assert agents_body["agentic_market"].endswith("/.well-known/agentic-market.json")

    # Check agent-card.json
    card_body = client.get("/.well-known/agent-card.json").json()
    assert card_body["agenticMarket"].endswith("/.well-known/agentic-market.json")






def test_agent_card_paid_skills_carry_x402_terms_matching_catalog() -> None:
    """Every paid catalog resource maps to a skill with price/network/asset/payTo/endpoint."""
    from app import agent_surface

    card = client.get("/.well-known/agent-card.json").json()
    pay_to = settings.x402_pay_to_address or agent_surface.DEFAULT_PAY_TO
    by_url = {}
    for sk in card["skills"]:
        x = sk.get("x402")
        if not x:
            continue
        assert x["network"] == settings.x402_default_network
        assert x["asset"] == agent_surface.BASE_USDC
        assert x["assetSymbol"] == "USDC"
        assert x["payTo"] == pay_to
        assert x["endpoint"]["url"].startswith("https://") or x["endpoint"]["url"].startswith("http")
        assert x["endpoint"]["method"] in {"GET", "POST"}
        if x["paid"]:
            assert int(x["amount"]) > 0
            assert x["scheme"] == "exact"
            assert sk["security"] == [{"x402": []}]
            by_url[x["endpoint"]["url"]] = x
        for field in ("id", "name", "description", "tags", "examples", "inputModes", "outputModes"):
            assert sk.get(field), (sk["id"], field)
    catalog = client.get("/.well-known/x402").json()
    for r in catalog["resource_details"]:
        if r["price"] == "free" or r["url"].endswith("/mn/property-check"):
            continue  # legacy MN alias is the same product as property-check-mn
        assert r["url"] in by_url, f"paid resource {r['url']} has no skill"
        assert by_url[r["url"]]["price"] == r["price"]
        assert by_url[r["url"]]["amount"] == str(agent_surface._price_to_atomic_usdc(r["price"]))


def test_agent_card_declares_canonical_a2a_x402_extension() -> None:
    from app import agent_surface

    card = client.get("/.well-known/agent-card.json").json()
    exts = {e["uri"]: e for e in card["capabilities"]["extensions"]}
    ext = exts[agent_surface.A2A_X402_EXTENSION_URI]
    assert ext["uri"].endswith("a2a-x402/blob/main/spec/v0.2")
    assert ext["params"]["network"] == settings.x402_default_network
    assert ext["params"]["asset"] == agent_surface.BASE_USDC
    assert agent_surface.A2A_X402_LEGACY_EXTENSION_URI in exts


def test_llms_txt_points_at_direct_mcp_not_smithery() -> None:
    """Smithery retires 2026-10-31; llms.txt must advertise the direct MCP URL."""
    text = client.get("/llms.txt").text
    assert "smithery.ai" not in text
    assert "run.tools" not in text
    assert "/mcp" in text.splitlines()[2]


def test_well_known_x402_trust_txt() -> None:
    response = client.get("/.well-known/x402-trust.txt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert (
        response.text.strip()
        == "x402-trust-verification=v1:MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAED_SXABnyL3_8nO1W_OsGPFjvKwfqyT3rOKfV93d5NS_uTyl8k9H9Xlfz7i3mnfYKyXZbuNMMtdMc-36uT4Y8YA"
    )


def test_well_known_sealkeeper_claim() -> None:
    response = client.get("/.well-known/sealkeeper-claim.txt")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.text.strip() == "0RjHz5XA2Zk2DtsG_HUwzLq5fru-4eTrwmSYLQJTwMo"

    card = client.get("/.well-known/agent-card.json").json()
    exts = {e["uri"]: e for e in card["capabilities"]["extensions"]}
    assert exts["https://sealkeeper.run/ext/claim"] == {
        "uri": "https://sealkeeper.run/ext/claim",
        "params": {"token": "0RjHz5XA2Zk2DtsG_HUwzLq5fru-4eTrwmSYLQJTwMo"},
    }
