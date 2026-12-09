"""Hostname matching helpers (exact domain or proper subdomain suffix)."""

from __future__ import annotations


def host_is_exact_or_subdomain(host: str, domain: str) -> bool:
    """True when *host* equals *domain* or is a subdomain of it (not a substring prefix)."""
    normalized_host = (host or "").lower().rstrip(".")
    normalized_domain = (domain or "").lower().rstrip(".")
    if not normalized_host or not normalized_domain:
        return False
    if normalized_host == normalized_domain:
        return True
    suffix = f".{normalized_domain}"
    return normalized_host.endswith(suffix)