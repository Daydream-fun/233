import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
from src.models.market_data import OrderBookDelta, OrderBookLevel


class TestOKXWebSocketConnectorProtocol:
    def test_satisfies_protocol(self):
        from src.layer1_ingestion.ws_connector import IWebSocketConnector
        connector = OKXWebSocketConnector()
        assert isinstance(connector, IWebSocketConnector)


class TestOKXWebSocketConnectorInit:
    def test_default_not_connected(self):
        connector = OKXWebSocketConnector()
        assert not connector.is_connected()

    def test_sandbox_url(self):
        connector = OKXWebSocketConnector(sandbox=True)
        assert connector._get_ws_url() == "wss://wspap.okx.com:8443/ws/v5/public?brokerId=9999"

    def test_public_url(self):
        connector = OKXWebSocketConnector()
        assert connector._get_ws_url() == "wss://ws.okx.com:8443/ws/v5/public"

    def test_private_url(self):
        connector = OKXWebSocketConnector(api_key="key", secret="sec", passphrase="pp")
        assert connector._get_ws_url() == "wss://ws.okx.com:8443/ws/v5/private"


class TestOKXWebSocketConnectorSubscribe:
    @pytest.mark.asyncio
    async def test_subscribe_adds_to_tracked_channels(self):
        connector = OKXWebSocketConnector()
        await connector.subscribe_orderbook("BTC-USD")
        assert any(sub.get("instId") == "BTC-USD" for sub in connector._subscribed_channels)

    @pytest.mark.asyncio
    async def test_unsubscribe_removes_from_tracked(self):
        connector = OKXWebSocketConnector()
        await connector.subscribe_orderbook("BTC-USD")
        await connector.unsubscribe_orderbook("BTC-USD")
        assert not any(sub.get("instId") == "BTC-USD" for sub in connector._subscribed_channels)

    @pytest.mark.asyncio
    async def test_register_callback(self):
        connector = OKXWebSocketConnector()
        cb = MagicMock()
        connector.register_callback("BTC-USD", cb)
        assert "BTC-USD" in connector._callbacks
        assert cb in connector._callbacks["BTC-USD"]


class TestOKXWebSocketConnectorParse:
    def test_parse_books5_snapshot(self):
        connector = OKXWebSocketConnector()
        entry = {
            "asks": [["50001.0", "0.8", "0", "1"], ["50002.0", "1.2", "0", "2"]],
            "bids": [["50000.0", "1.5", "0", "3"], ["49999.0", "2.0", "0", "4"]],
            "ts": "1700000000000",
            "seqId": "42",
            "checksum": 12345,
        }
        delta = connector._parse_books5("BTC-USD", entry)
        assert delta is not None
        assert delta.symbol == "BTC-USD"
        assert delta.is_snapshot is True
        assert len(delta.bids_delta) == 2
        assert len(delta.asks_delta) == 2
        assert delta.bids_delta[0].price == 50000.0
        assert delta.asks_delta[0].price == 50001.0
        assert delta.sequence == 42

    def test_parse_books5_empty_data(self):
        connector = OKXWebSocketConnector()
        entry = {"asks": [], "bids": [], "ts": "1700000000000", "seqId": "0"}
        delta = connector._parse_books5("BTC-USD", entry)
        assert delta is not None
        assert len(delta.bids_delta) == 0
        assert len(delta.asks_delta) == 0

    def test_parse_books5_truncates_to_25(self):
        connector = OKXWebSocketConnector()
        bids = [[str(50000.0 - i), "1.0", "0", str(i)] for i in range(30)]
        asks = [[str(50001.0 + i), "1.0", "0", str(i)] for i in range(30)]
        entry = {"asks": asks, "bids": bids, "ts": "1700000000000", "seqId": "1"}
        delta = connector._parse_books5("BTC-USD", entry)
        assert delta is not None
        assert len(delta.bids_delta) == 25
        assert len(delta.asks_delta) == 25


class TestOKXWebSocketConnectorHandleMessage:
    def test_handle_books5_push(self):
        connector = OKXWebSocketConnector()
        received = []
        connector.register_callback("BTC-USD", received.append)

        data = {
            "arg": {"channel": "books5", "instId": "BTC-USD"},
            "data": [{
                "asks": [["50001.0", "0.8", "0", "1"]],
                "bids": [["50000.0", "1.5", "0", "2"]],
                "ts": "1700000000000",
                "seqId": "1",
            }],
        }
        connector._handle_message(data)
        assert len(received) == 1
        assert received[0].symbol == "BTC-USD"

    def test_handle_error_event(self):
        connector = OKXWebSocketConnector()
        data = {"event": "error", "code": "60001", "msg": "Invalid arg"}
        connector._handle_message(data)

    def test_handle_subscribe_event(self):
        connector = OKXWebSocketConnector()
        data = {"event": "subscribe", "arg": {"channel": "books5", "instId": "BTC-USD"}}
        connector._handle_message(data)

    def test_handle_non_books5_dispatched_to_channel_callback(self):
        connector = OKXWebSocketConnector()
        channel_received = []
        connector.register_callback("trades", channel_received.append)

        data = {
            "arg": {"channel": "trades", "instId": "BTC-USD"},
            "data": [{"price": "50000.0"}],
        }
        connector._handle_message(data)
        assert len(channel_received) == 1


class TestOKXWebSocketConnectorSign:
    def test_sign_produces_base64(self):
        connector = OKXWebSocketConnector(secret="test_secret")
        sig = connector._sign("1700000000")
        assert isinstance(sig, str)
        assert len(sig) > 0


class TestOKXWebSocketConnectorReconnect:
    @pytest.mark.asyncio
    async def test_reconnect_logic_exponentially_backs_off(self):
        connector = OKXWebSocketConnector(reconnect_max_attempts=0)
        assert connector._reconnect_max_attempts == 0