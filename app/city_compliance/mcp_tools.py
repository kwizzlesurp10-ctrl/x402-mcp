"""MCP-facing wrappers around the US City Open-Data Compliance Network.

Thin packaging only — no new product surface. Catalog + free samples hit the
in-process registry; paid checks route through the same HTTP x402 URLs external
buyers use (``pay_and_fetch`` / ``get_payment_requirements``).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.city_compliance import agentmail, gate, publish, registry
from app.config import settings


def _catalog_payload() -> dict[str, Any]:
    base = settings.public_base_url.rstrip("/")
    cities = registry.list_cities()
    return {
        "network": "us-city-open-data-compliance",
        "price": settings.city_network_price,
        "network_caip2": settings.x402_default_network,
        "city_count": len(cities),
        "cities": cities,
        "catalog_url": f"{base}/us/cities",
        "golden_path": {
            "1_catalog": "list_us_cities (this tool) or GET /us/cities",
            "2_sample": (
                "get_us_city_property_sample(city_code=…) — free fixed-address "
                "shape check before paying"
            ),
            "3_paid": (
                "city.check(city_code=…, address=…) — MCP seller x402: unpaid "
                "returns PaymentRequired; retry with _meta['x402/payment']"
            ),
            "http_equivalent": (
                f"GET {base}/us/{{code}}/property-check?address=… "
                "with PAYMENT-SIGNATURE after 402"
            ),
        },
        "note": (
            "Each city is a separate paid resource at /us/{code}/property-check. "
            "Minneapolis (mn) is also available at canonical /mn/property-check."
        ),
    }


async def list_us_cities(*, agent_id: str | None = None) -> dict[str, Any]:
    """Free machine catalog — same payload shape as GET /us/cities + MCP path."""
    payload = _catalog_payload()
    await agentmail.notify_city_call_async(
        "catalog",
        channel="mcp",
        agent_id=agent_id,
        price=settings.city_network_price,
        detail=f"city_count={payload['city_count']}",
    )
    return payload


async def get_us_city_property_sample(
    city_code: str,
    *,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """Free fixed-address sample for one city (no payment)."""
    code = (city_code or "").strip().lower()
    try:
        mod = registry.get_city(code)
    except KeyError:
        await agentmail.notify_city_call_async(
            "error",
            city_code=code or None,
            channel="mcp",
            agent_id=agent_id,
            detail="unknown_city",
        )
        return {
            "error": "unknown_city",
            "city": city_code,
            "known": list(registry.known_codes()),
            "catalog_url": f"{settings.public_base_url.rstrip('/')}/us/cities",
            "hint": "Call list_us_cities() for codes, paid_url, and sample_address.",
        }

    spec = mod.SPEC
    try:
        raw = await mod.check_property(spec.sample_address)
        report = publish.prepare_city_report(
            raw, spec=spec, address_fallback=spec.sample_address
        )
    except Exception as exc:  # noqa: BLE001 — surface upstream failure to agent
        await agentmail.notify_city_call_async(
            "error",
            city_code=spec.code,
            city_name=spec.name,
            state=spec.state,
            channel="mcp",
            agent_id=agent_id,
            address=spec.sample_address,
            detail=f"upstream_open_data_unavailable:{type(exc).__name__}",
        )
        return {
            "error": "upstream_open_data_unavailable",
            "city": spec.code,
            "detail": "city open-data source timed out or refused; retry shortly",
            "exception_type": type(exc).__name__,
            "upstream_error": f"{type(exc).__name__}: {exc}"[:240],
            "sample_url": gate.sample_url(spec),
            "paid_url": gate.resource_url(spec),
        }

    paid = gate.resource_url(spec)
    await agentmail.notify_city_call_async(
        "sample",
        city_code=spec.code,
        city_name=spec.name,
        state=spec.state,
        channel="mcp",
        agent_id=agent_id,
        address=spec.sample_address,
        price=gate.price_for(spec),
        verdict=agentmail.verdict_from_report(report),
        paid=False,
    )
    return {
        "sample": True,
        "city": spec.code,
        "name": spec.name,
        "state": spec.state,
        "sample_address": spec.sample_address,
        "note": spec.sample_note,
        "paid_endpoint": paid,
        "paid_url": paid,
        "sample_url": gate.sample_url(spec),
        "price": gate.price_for(spec),
        "network": settings.x402_default_network,
        "report": report,
        "next": {
            "action": "city.check",
            "city_code": spec.code,
            "address": "<street address 1-120 chars>",
            "mcp_payment_meta": "x402/payment",
            "http": f"{paid}?address=<url-encoded street>",
            "note": (
                "Sample is a fixed address only. Pay for an arbitrary address "
                "via city.check (MCP PaymentRequired → _meta x402/payment) or "
                "HTTP pay_and_fetch on paid_url."
            ),
        },
    }


def _paid_url(city_code: str, address: str) -> tuple[Any, str] | dict[str, Any]:
    code = (city_code or "").strip().lower()
    try:
        mod = registry.get_city(code)
    except KeyError:
        return {
            "error": "unknown_city",
            "city": city_code,
            "known": list(registry.known_codes()),
            "catalog_url": f"{settings.public_base_url.rstrip('/')}/us/cities",
        }
    addr = (address or "").strip()
    if not addr or len(addr) > 120:
        return {
            "error": "invalid_address",
            "detail": "address must be 1-120 chars",
            "city": code,
            "sample_address": mod.SPEC.sample_address,
            "hint": (
                f"Try get_us_city_property_sample(city_code={code!r}) for a free "
                "fixed-address report first."
            ),
        }
    url = f"{gate.resource_url(mod.SPEC)}?address={quote(addr, safe='')}"
    return mod, url


async def check_us_city_property(
    city_code: str,
    address: str,
    *,
    max_price_usdc: float | None = None,
    preferred_network: str | None = None,
    agent_id: str | None = None,
) -> dict[str, Any]:
    """Seller execution path for city.check after MCP x402 payment is verified.

    Unpaid calls are rejected by the MCP payment wrapper (PaymentRequired).
    ``max_price_usdc`` / ``preferred_network`` are ignored here (buyer-side knobs).
    """
    resolved = _paid_url(city_code, address)
    if isinstance(resolved, dict):
        await agentmail.notify_city_call_async(
            "error",
            city_code=(city_code or "").strip().lower() or None,
            channel="mcp",
            agent_id=agent_id,
            address=(address or "").strip() or None,
            detail=str(resolved.get("error")),
        )
        return resolved
    mod, url = resolved
    spec = mod.SPEC
    price = gate.price_for(spec)
    addr = address.strip()

    try:
        raw = await mod.check_property(addr)
        report = publish.prepare_city_report(raw, spec=spec, address_fallback=addr)
    except Exception:  # noqa: BLE001 — surface upstream failure to agent
        await agentmail.notify_city_call_async(
            "error",
            city_code=spec.code,
            city_name=spec.name,
            state=spec.state,
            channel="mcp",
            agent_id=agent_id,
            address=addr,
            price=price,
            paid=True,
            detail="upstream_open_data_unavailable",
        )
        return {
            "error": "upstream_open_data_unavailable",
            "city": spec.code,
            "detail": "payment accepted; city open-data join failed; contact seller",
            "paid_url": url,
        }

    await agentmail.notify_city_call_async(
        "paid_mcp",
        city_code=spec.code,
        city_name=spec.name,
        state=spec.state,
        channel="mcp",
        agent_id=agent_id,
        address=addr,
        price=price,
        verdict=agentmail.verdict_from_report(report),
        paid=True,
    )
    payload = {
        "paid": True,
        "city": spec.code,
        "address": addr,
        "paid_url": url,
        "sample_url": gate.sample_url(spec),
        "price": price,
        "network": settings.x402_default_network,
        "report": report,
    }
    from app.delivery_store import stash_pending_delivery_body

    stash_pending_delivery_body(payload)
    return payload
