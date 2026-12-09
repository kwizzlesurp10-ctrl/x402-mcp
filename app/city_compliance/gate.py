"""Shared x402 challenge + settle path for US city network products.

Mirrors the MN product wire protocol (402-before-validation, fingerprint,
Bazaar discovery extension) without coupling to ``mn_compliance``.
"""

from __future__ import annotations

from typing import Any

from app.city_compliance.models import CitySpec
from app.config import settings
from app.discovery_schemas import ADDRESS_QUERY_SCHEMA, city_path_params_schema

CITY_ROUTE_TEMPLATE = "/us/:city_code/property-check"


def resource_url(city: CitySpec) -> str:
    return f"{settings.public_base_url.rstrip('/')}/us/{city.code}/property-check"


def sample_url(city: CitySpec) -> str:
    return f"{resource_url(city)}/sample"


def product_id(city: CitySpec) -> str:
    return f"{city.product_id_prefix}-{city.code}-property-check"


def price_for(city: CitySpec) -> str:
    return getattr(settings, city.price_setting)


def build_payment_required_header(
    city: CitySpec,
    *,
    input_example: dict[str, Any],
    output_example: dict[str, Any],
) -> str:
    from app import challenge_cache
    from app.city_compliance import registry
    from app.models import BuildSellerRequirementsInput
    from app.x402_services import build_seller_requirements

    network = settings.x402_default_network
    price = price_for(city)
    res = resource_url(city)
    tags = list(city.tags)
    input_schema = ADDRESS_QUERY_SCHEMA

    public_codes = registry.public_codes()
    if city.code in public_codes:
        route_template: str | None = CITY_ROUTE_TEMPLATE
        path_params: dict[str, str] | None = {"city_code": city.code}
        path_params_schema: dict[str, Any] | None = city_path_params_schema(public_codes)
    else:
        route_template = None
        path_params = None
        path_params_schema = None

    fp = challenge_cache.fingerprint(
        network=network,
        price=price,
        resource=res,
        pay_to=settings.x402_pay_to_address,
        discoverable=settings.bazaar_discoverable,
        description=city.description,
        input_example=input_example,
        input_schema=input_schema,
        output_example=output_example,
        service_name=city.service_name,
        service_tags=tags,
        route_template=route_template,
        path_params=path_params,
        path_params_schema=path_params_schema,
    )

    def _build() -> str:
        return build_seller_requirements(
            BuildSellerRequirementsInput(
                network=network,
                price=price,
                description=city.description,
                resource_url=res,
                mime_type="application/json",
                discovery_method="GET",
                discovery_input_example=input_example,
                discovery_input_schema=input_schema,
                discovery_output_example=output_example,
                discovery_route_template=route_template,
                discovery_path_params=path_params,
                discovery_path_params_schema=path_params_schema,
                service_name=city.service_name,
                service_tags=tags,
            )
        )["payment_required_header"]

    return challenge_cache.get_or_build(product_id(city), fp, _build)


async def verify_payment(payment_signature: str, payment_required: str) -> dict:
    from app.models import VerifyPaymentInput
    from app import x402_services

    return await x402_services.verify_payment_payload(
        VerifyPaymentInput(
            payment_signature=payment_signature,
            payment_required=payment_required,
        )
    )


async def settle_payment(payment_signature: str, payment_required: str) -> dict:
    from app.models import VerifyPaymentInput
    from app import x402_services

    return await x402_services.settle_payment_after_verify(
        VerifyPaymentInput(
            payment_signature=payment_signature,
            payment_required=payment_required,
        )
    )


async def verify_and_settle(payment_signature: str, payment_required: str) -> dict:
    from app.models import VerifyPaymentInput
    from app.x402_services import _verify_and_settle_payment

    return await _verify_and_settle_payment(
        VerifyPaymentInput(
            payment_signature=payment_signature,
            payment_required=payment_required,
        )
    )
