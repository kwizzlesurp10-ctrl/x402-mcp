"""Verify GET /server.json and robots.txt exposure on x402-mcp."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def test_get_server_json_returns_root_manifest_with_cors() -> None:
    from app.main import app

    client = TestClient(app)
    expected = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    resp = client.get("/server.json", headers={"Origin": "https://www.x402scan.com"})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "*"
    assert resp.json() == expected


def test_robots_txt_allows_server_json() -> None:
    from app.main import app

    client = TestClient(app)
    resp = client.get("/robots.txt")
    assert resp.status_code == 200
    assert "Allow: /server.json" in resp.text
