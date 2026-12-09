"""Tests for registered-domain / subdomain host matching."""

from __future__ import annotations

from app.host_match import host_is_exact_or_subdomain


def test_exact_domain_match() -> None:
    assert host_is_exact_or_subdomain("kwizzle.com", "kwizzle.com") is True


def test_subdomain_match() -> None:
    assert host_is_exact_or_subdomain("app.kwizzle.com", "kwizzle.com") is True


def test_substring_prefix_is_not_a_match() -> None:
    assert host_is_exact_or_subdomain("notkwizzle.com", "kwizzle.com") is False
    assert host_is_exact_or_subdomain("evilkwizzle.com", "kwizzle.com") is False
    assert host_is_exact_or_subdomain("kwizzle.com.evil.com", "kwizzle.com") is False


def test_landing_dashboard_host_resolution() -> None:
    from starlette.requests import Request

    from app.main import _landing_page_html

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"host", b"kwizzle.com.evil.com")],
        "query_string": b"",
        "client": ("1.2.3.4", 12345),
        "server": ("kwizzle.com.evil.com", 443),
        "scheme": "https",
        "root_path": "",
    }
    request = Request(scope)
    html = _landing_page_html(request)
    assert "dashboard.kwizzle.com.evil.com" in html

    scope["headers"] = [(b"host", b"www.kwizzle.com")]
    request = Request(scope)
    html = _landing_page_html(request)
    assert "dashboard.kwizzle.com" in html