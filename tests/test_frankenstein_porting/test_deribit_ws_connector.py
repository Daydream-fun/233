import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer1_ingestion.deribit_ws_connector import DeribitWebSocketConnector
from src.models.market_data import OrderBookDelta, OrderBookLevel


class TestDeribitWebSocketConnectorProtocol:
    def test_satisfies_protocol(self):
        from src.layer1_ingestion.ws_connector import IWebSocketConnector
        connector = DeribitWebSocketConnector()
        assert isinstance(connector, IWebSocketConnector)


class TestDeribitWebSocketConnectorInit:
    def test_default_not_connected(self):
        connector = DeribitWebSocketConnector()
        assert not connector.is_connected()

    def test_production_url(self):
        connector = DeribitWebSocketConnector()
        assert connector._get_ws_url() == "wss://www.deribit.com/ws/api/v2"

    def test_testnet_url(self):
        connector = DeribitWebSocketConnector(sandbox=True)
        assert connector._get_ws_url() == "wss://test.deribit.com/ws/api/v2"


class TestDeribitWebSocketConnectorSubscribe:
    @pytest.mark.asyncio
    async def test_subscribe_creates_book_channel(self):
        connector = DeribitWebSocketConnector()
        await connector.subscribe_orderbook("BTC-PERP")
        assert "book.BTC-PERP.raw" in connector._subscribed_channels

    @pytest.mark.asyncio
    async def test_unsubscribe_removes_channel(self):
        connector = DeribitWebSocketConnector()
        await connector.subscribe_orderbook("BTC-PERP")
        await connector.unsubscribe_orderbook("BTC-PERP")
        assert "book.BTC-PERP.raw" not in connector._subscribed_channels

    @pytest.mark.asyncio
    async def test_register_callback(self):
        connector = DeribitWebSocketConnector()
        cb = MagicMock()
        connector.register_callback("BTC-PERP", cb)
        assert "BTC-PERP" in connector._callbacks


class TestDeribitWebSocketConnectorParse:
    def test_parse_book_update_dict_format(self):
        connector = DeribitWebSocketConnector()
        data = {
            "bids": [{"price": 50000.0, "amount": 1.5}, {"price": 49999.0, "amount": 2.0}],
            "asks": [{"price": 50001.0, "amount": 0.8}],
            "timestamp": 1700000000000,
            "change_id": 100,
        }
        delta = connector._parse_book_update("BTC-PERP", data)
        assert delta is not None
        assert delta.symbol == "BTC-PERP"
        assert delta.is_snapshot is True
        assert len(delta.bids_delta) == 2
        assert len(delta.asks_delta) == 1
        assert delta.bids_delta[0].price == 50000.0
        assert delta.sequence == 100

    def test_parse_book_update_array_format(self):
        connector = DeribitWebSocketConnector()
        data = {
            "bids": [[50000.0, 1.5], [49999.0, 2.0]],
            "asks": [[50001.0, 0.8]],
            "timestamp": 1700000000000,
            "prev_change_id": 99,
            "change_id": 100,
        }
        delta = connector._parse_book_update("BTC-PERP", data)
        assert delta is not None
        assert delta.is_snapshot is False
        assert len(delta.bids_delta) == 2

    def test_parse_book_update_empty(self):
        connector = DeribitWebSocketConnector()
        data = {"bids": [], "asks": [], "timestamp": 1700000000000}
        delta = connector._parse_book_update("BTC-PERP", data)
        assert delta is not None
        assert len(delta.bids_delta) == 0
        assert len(delta.asks_delta) == 0

    def test_parse_book_update_truncates_to_25(self):
        connector = DeribitWebSocketConnector()
        bids = [{"price": 50000.0 - i, "amount": 1.0} for i in range(30)]
        asks = [{"price": 50001.0 + i, "amount": 1.0} for i in range(30)]
        data = {"bids": bids, "asks": asks, "timestamp": 1700000000000, "change_id": 1}
        delta = connector._parse_book_update("BTC-PERP", data)
        assert delta is not None
        assert len(delta.bids_delta) == 25
        assert len(delta.asks_delta) == 25


class TestDeribitWebSocketConnectorHandleMessage:
    def test_handle_subscription_push(self):
        connector = DeribitWebSocketConnector()
        received = []
        connector.register_callback("BTC-PERP", received.append)

        data = {
            "method": "subscription",
            "params": {
                "channel": "book.BTC-PERP.raw",
                "data": {
                    "bids": [{"price": 50000.0, "amount": 1.5}],
                    "asks": [{"price": 50001.0, "amount": 0.8}],
                    "timestamp": 1700000000000,
                    "change_id": 1,
                },
            },
        }
        connector._handle_message(data)
        assert len(received) == 1
        assert received[0].symbol == "BTC-PERP"

    def test_handle_non_subscription_ignored(self):
        connector = DeribitWebSocketConnector()
        received = []
        connector.register_callback("BTC-PERP", received.append)

        data = {"jsonrpc": "2.0", "id": 1, "result": "ok"}
        connector._handle_message(data)
        assert len(received) == 0

    def test_handle_non_book_channel_ignored(self):
        connector = DeribitWebSocketConnector()
        received = []
        connector.register_callback("BTC-PERP", received.append)

        data = {
            "method": "subscription",
            "params": {
                "channel": "ticker.BTC-PERP.raw",
                "data": {"last_price": 50000.0},
            },
        }
        connector._handle_message(data)
        assert len(received) == 0


class TestDeribitWebSocketConnectorSign:
    def test_sign_produces_base64(self):
        connector = DeribitWebSocketConnector(secret="test_secret")
        sig = connector._sign(1700000000000, "1700000000000")
        assert isinstance(sig, str)
        assert len(sig) > 0


class TestDeribitWebSocketConnectorChannelExtract:
    def test_extract_symbol_from_book_channel(self):
        connector = DeribitWebSocketConnector()
        assert connector._extract_symbol_from_channel("book.BTC-PERP.raw") == "BTC-PERP"

    def test_extract_symbol_from_malformed_channel(self):
        connector = DeribitWebSocketConnector()
        assert connector._extract_symbol_from_channel("book") == ""