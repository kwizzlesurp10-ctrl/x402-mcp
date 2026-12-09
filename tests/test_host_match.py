"""Tests for registered-domain / subdomain host matching."""

from __future__ import annotations

from app.host_match import host_is_exact_or_subdomain


def test_exact_domain_match() -> None:
    assert host_is_exact_or_subdomain("kwizzlesurp.com", "kwizzlesurp.com") is True


def test_subdomain_match() -> None:
    assert host_is_exact_or_subdomain("app.kwizzlesurp.com", "kwizzlesurp.com") is True


def test_substring_prefix_is_not_a_match() -> None:
    assert host_is_exact_or_subdomain("notkwizzlesurp.com", "kwizzlesurp.com") is False
    assert host_is_exact_or_subdomain("evilkwizzlesurp.com", "kwizzlesurp.com") is False
    assert host_is_exact_or_subdomain("kwizzlesurp.com.evil.com", "kwizzlesurp.com") is False


def test_landing_dashboard_host_resolution() -> None:
    from starlette.requests import Request

    from app.main import _landing_page_html

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"host", b"kwizzlesurp.com.evil.com")],
        "query_string": b"",
        "client": ("1.2.3.4", 12345),
        "server": ("kwizzlesurp.com.evil.com", 443),
        "scheme": "https",
        "root_path": "",
    }
    request = Request(scope)
    html = _landing_page_html(request)
    assert 'href="https://dashboard.kwizzlesurp.com.evil.com"' in html
    assert 'href="https://dashboard.kwizzlesurp.com"' not in html

    scope["headers"] = [(b"host", b"www.kwizzlesurp.com")]
    request = Request(scope)
    html = _landing_page_html(request)
    assert 'href="https://dashboard.kwizzlesurp.com"' in html
    assert "dashboard.www.kwizzlesurp.com" not in html

    scope["headers"] = [(b"host", b"kwizzlesurp.com")]
    request = Request(scope)
    html = _landing_page_html(request)
    assert 'href="https://dashboard.kwizzlesurp.com"' in html