"""Tests for sale-watch Base RPC helpers."""

from __future__ import annotations

import json
import os
import urllib.error
from unittest.mock import patch

import pytest

from scripts import sale_watch_run
from scripts.sale_watch_base import (
    MAX_ATTEMPTS_PER_URL,
    RpcClientError,
    RpcHeadLagError,
    RpcInfrastructureError,
    fetch_transfer_logs,
    pay_to_transfer_topic,
    rpc_call,
    rpc_endpoint_urls,
)
from scripts.sale_watch_detect import StrangerPayment


def test_rpc_endpoint_urls_prefers_base_rpc_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BASE_RPC_URL", "https://custom-rpc.example")
    monkeypatch.setenv("RPC", "https://legacy.example")
    urls = rpc_endpoint_urls()
    assert urls[0] == "https://custom-rpc.example"
    assert "https://legacy.example" in urls
    assert "https://base-rpc.publicnode.com" in urls


def test_pay_to_transfer_topic() -> None:
    pay_to = "0x0d25A44f74868eCE53B305C97139CF4B62963410"
    topic = pay_to_transfer_topic(pay_to)
    assert topic.endswith(pay_to[2:].lower())
    assert len(topic) == 66


class _FakeHttpResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._body = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_rpc_call_rotates_on_retryable_failure() -> None:
    responses: list[object] = [
        urllib.error.HTTPError("https://a", 429, "Too Many Requests", {}, None),
        _FakeHttpResponse({"jsonrpc": "2.0", "id": 1, "result": "0x10"}),
    ]

    def fake_urlopen(req, timeout=45):
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=fake_urlopen
    ):
        assert rpc_call("eth_blockNumber", [], endpoints=["https://a", "https://b"]) == "0x10"


def test_rpc_call_raises_infrastructure_when_all_fail() -> None:
    def always_429(req, timeout=45):
        raise urllib.error.HTTPError("https://a", 429, "Too Many Requests", {}, None)

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=always_429
    ):
        with pytest.raises(RpcInfrastructureError):
            rpc_call("eth_blockNumber", [], endpoints=["https://only.example"])


def test_fetch_transfer_logs_chunks_range() -> None:
    calls: list[tuple[int, int]] = []

    def fake_rpc(method, params):
        assert method == "eth_getLogs"
        filt = params[0]
        from_b = int(filt["fromBlock"], 16)
        to_b = int(filt["toBlock"], 16)
        calls.append((from_b, to_b))
        return []

    fetch_transfer_logs(
        fake_rpc,
        usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
        pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
        start_block=0,
        end_block=2000,
        chunk_size=900,
    )
    assert calls == [(0, 899), (900, 1799), (1800, 2000)]


def test_rpc_call_non_retryable_raises_client_error() -> None:
    def bad_request(req, timeout=45):
        raise urllib.error.HTTPError("https://a", 400, "Bad Request", {}, None)

    with patch("urllib.request.urlopen", side_effect=bad_request):
        with pytest.raises(RpcClientError):
            rpc_call("eth_blockNumber", [], endpoints=["https://a"])


def test_rpc_call_retries_and_rotates_on_head_lag() -> None:
    head_lag_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "error": {
            "code": -32602,
            "message": (
                "block range extends beyond current head block: "
                "requested 66256313, head 66256269"
            ),
        },
    }
    seen_urls: list[str] = []

    def fake_urlopen(req, timeout=45):
        seen_urls.append(req.full_url)
        if req.full_url == "https://a":
            return _FakeHttpResponse(head_lag_payload)
        return _FakeHttpResponse({"jsonrpc": "2.0", "id": 1, "result": [{"log": 1}]})

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=fake_urlopen
    ):
        result = rpc_call("eth_getLogs", [{}], endpoints=["https://a", "https://b"])

    assert result == [{"log": 1}]
    assert seen_urls == ["https://a"] * MAX_ATTEMPTS_PER_URL + ["https://b"]


def test_rpc_call_raises_head_lag_error_with_parsed_head_when_all_lag() -> None:
    def always_lag(req, timeout=45):
        return _FakeHttpResponse(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {
                    "code": -32602,
                    "message": (
                        "block range extends beyond current head block: "
                        "requested 66256313, head 66256269"
                    ),
                },
            }
        )

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=always_lag
    ):
        with pytest.raises(RpcHeadLagError) as exc_info:
            rpc_call("eth_getLogs", [{}], endpoints=["https://only.example"])

    assert isinstance(exc_info.value, RpcInfrastructureError)
    assert exc_info.value.head_block == 66256269


def test_rpc_call_head_lag_variants_and_hex_head_parsing() -> None:
    def hex_lag(req, timeout=45):
        return _FakeHttpResponse(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {
                    "code": -32602,
                    "message": "toBlock exceeds latest block 0x3f2fcad",
                },
            }
        )

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=hex_lag
    ):
        with pytest.raises(RpcHeadLagError) as exc_info:
            rpc_call("eth_getLogs", [{}], endpoints=["https://only.example"])
    assert exc_info.value.head_block == 0x3F2FCAD

    def unnumbered_lag(req, timeout=45):
        return _FakeHttpResponse(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {
                    "code": -32602,
                    "message": "block range is after last accepted block",
                },
            }
        )

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=unnumbered_lag
    ):
        with pytest.raises(RpcHeadLagError) as exc_info2:
            rpc_call("eth_getLogs", [{}], endpoints=["https://only.example"])
    assert exc_info2.value.head_block is None


def test_rpc_call_non_head_lag_32602_still_raises_client_error() -> None:
    calls = 0

    def invalid_params(req, timeout=45):
        nonlocal calls
        calls += 1
        return _FakeHttpResponse(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {
                    "code": -32602,
                    "message": "invalid argument 0: hex string without 0x prefix",
                },
            }
        )

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=invalid_params
    ):
        with pytest.raises(RpcClientError):
            rpc_call("eth_getLogs", [{}], endpoints=["https://a", "https://b"])

    assert calls == 1


def test_fetch_transfer_logs_clamps_tail_chunk_on_head_lag() -> None:
    calls: list[tuple[int, int]] = []

    def fake_rpc(method, params):
        filt = params[0]
        from_b = int(filt["fromBlock"], 16)
        to_b = int(filt["toBlock"], 16)
        calls.append((from_b, to_b))
        if to_b > 1950:
            raise RpcHeadLagError("beyond head", head_block=1950)
        return [{"from": from_b, "to": to_b}]

    logs = fetch_transfer_logs(
        fake_rpc,
        usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
        pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
        start_block=0,
        end_block=2000,
        chunk_size=900,
    )
    assert calls == [(0, 899), (900, 1799), (1800, 2000), (1800, 1950)]
    assert logs == [
        {"from": 0, "to": 899},
        {"from": 900, "to": 1799},
        {"from": 1800, "to": 1950},
    ]


def test_fetch_transfer_logs_returns_collected_when_current_exceeds_head_block() -> None:
    calls: list[tuple[int, int]] = []

    def fake_rpc(method, params):
        filt = params[0]
        from_b = int(filt["fromBlock"], 16)
        to_b = int(filt["toBlock"], 16)
        calls.append((from_b, to_b))
        if to_b > 1799:
            raise RpcHeadLagError("beyond head", head_block=1750)
        return [{"from": from_b, "to": to_b}]

    logs = fetch_transfer_logs(
        fake_rpc,
        usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
        pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
        start_block=0,
        end_block=2000,
        chunk_size=900,
    )
    assert calls == [(0, 899), (900, 1799), (1800, 2000)]
    assert logs == [{"from": 0, "to": 899}, {"from": 900, "to": 1799}]


def test_fetch_transfer_logs_reraises_head_lag_without_usable_head_block() -> None:
    def lag_no_head(method, params):
        raise RpcHeadLagError("beyond head", head_block=None)

    with pytest.raises(RpcHeadLagError):
        fetch_transfer_logs(
            lag_no_head,
            usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
            pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
            start_block=0,
            end_block=2000,
            chunk_size=900,
        )

    def lag_non_decreasing_head(method, params):
        raise RpcHeadLagError("beyond head", head_block=2000)

    with pytest.raises(RpcHeadLagError):
        fetch_transfer_logs(
            lag_non_decreasing_head,
            usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
            pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
            start_block=0,
            end_block=2000,
            chunk_size=900,
        )


def test_chain_strangers_skips_on_head_lag_and_main_uses_ledger_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usdc = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
    pay_to = "0x0d25a44f74868ece53b305c97139cf4b62963410"
    ours = {"0x67ffc9b439ae24b0f7c7ca837c4adfafa06f9d38"}

    with patch.object(sale_watch_run, "latest_block_number", return_value=66256313), patch.object(
        sale_watch_run,
        "fetch_transfer_logs",
        side_effect=RpcHeadLagError("all endpoints lag", head_block=None),
    ):
        strangers, ok, _start, _end = sale_watch_run._chain_strangers(usdc, pay_to, ours)

    assert strangers == []
    assert ok is False

    ledger_sale = StrangerPayment(
        payer="0x79f896ff38691931fc2494610c106ad755e6f758",
        amount_usdc=0.01,
        tx="0xd83d4696e5ffadbb85e97173d13b7596690cddd57795724a084dfc0232ebcaa5",
        block=None,
        product_id="mn-property-check",
        source="ledger",
        source_service="x402-mcp.onrender.com",
    )
    opened: list[tuple[str, str]] = []

    class _FakeAlerter:
        def __init__(self, repo: str, label: str, max_alerts_per_run: int = 15) -> None:
            self.repo = repo

        def alert(self, key: str, title: str, body: str) -> bool:
            opened.append((key, title))
            return True

        def summary(self) -> str:
            return f"opened {len(opened)}"

    monkeypatch.setenv("PAY_TO", pay_to)
    monkeypatch.setenv("USDC", usdc)
    monkeypatch.setenv("OUR_WALLETS", next(iter(ours)))
    monkeypatch.setenv("GH_REPO", "kwizzlesurp10-ctrl/x402-mcp")

    with patch.object(sale_watch_run, "latest_block_number", return_value=66256313), patch.object(
        sale_watch_run,
        "fetch_transfer_logs",
        side_effect=RpcHeadLagError("all endpoints lag", head_block=None),
    ), patch.object(
        sale_watch_run, "_ledger_strangers", return_value=([ledger_sale], True)
    ), patch.object(
        sale_watch_run, "Alerter", _FakeAlerter
    ):
        rc = sale_watch_run.main()

    assert rc == 0
    assert len(opened) == 1
    assert "External sale" in opened[0][1]


def test_fetch_transfer_logs_with_rpc_call_recovers_from_publicnode_head_lag() -> None:
    seen_ranges: list[tuple[int, int]] = []
    head = 66256269

    def fake_urlopen(req, timeout=45):
        body = json.loads(req.data.decode())
        filt = body["params"][0]
        from_b = int(filt["fromBlock"], 16)
        to_b = int(filt["toBlock"], 16)
        seen_ranges.append((from_b, to_b))
        if to_b > head:
            return _FakeHttpResponse(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "error": {
                        "code": -32602,
                        "message": (
                            "block range extends beyond current head block: "
                            f"requested {to_b}, head {head}"
                        ),
                    },
                }
            )
        return _FakeHttpResponse(
            {"jsonrpc": "2.0", "id": 1, "result": [{"range": [from_b, to_b]}]}
        )

    with patch("scripts.sale_watch_base.time.sleep"), patch(
        "urllib.request.urlopen", side_effect=fake_urlopen
    ):
        logs = fetch_transfer_logs(
            lambda method, params: rpc_call(
                method, params, endpoints=["https://base-rpc.publicnode.com"]
            ),
            usdc="0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
            pay_to="0x0d25A44f74868eCE53B305C97139CF4B62963410",
            start_block=66255413,
            end_block=66256313,
            chunk_size=900,
        )

    assert logs == [{"range": [66255413, 66256269]}]
    assert seen_ranges[-1] == (66255413, 66256269)


def test_live_eth_block_number() -> None:
    if os.environ.get("RUN_LIVE_RPC") != "1":
        pytest.skip("set RUN_LIVE_RPC=1 to hit public Base RPC")
    result = rpc_call("eth_blockNumber", [])
    assert isinstance(result, str) and result.startswith("0x")
    assert int(result, 16) > 0
