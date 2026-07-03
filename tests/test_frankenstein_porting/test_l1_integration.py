import asyncio
import time
from typing import Callable, Dict, List
from unittest.mock import MagicMock

import pytest

from src.infrastructure.redis_bus import _InMemoryFallback
from src.layer1_ingestion.hummingbot_adapter import HummingbotOrderBookTracker
from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
from src.layer1_ingestion.deribit_ws_connector import DeribitWebSocketConnector
from src.layer1_ingestion.ws_connector import IWebSocketConnector
from src.models.market_data import OrderBookDelta, OrderBookLevel


class _MockWS:
    def __init__(self):
        self._connected = False
        self._callbacks: Dict[str, List[Callable]] = {}
        self._subscriptions: List[str] = []

    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        self._subscriptions.append(symbol)

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        if symbol in self._subscriptions:
            self._subscriptions.remove(symbol)

    def register_callback(self, symbol: str, callback: Callable) -> None:
        self._callbacks.setdefault(symbol, []).append(callback)

    def push_snapshot(self, symbol: str, bids, asks, seq: int = 1):
        delta = OrderBookDelta(
            symbol=symbol,
            exchange_timestamp=time.time(),
            local_timestamp=time.time(),
            bids_delta=tuple(OrderBookLevel(price=p, size=s) for p, s in bids),
            asks_delta=tuple(OrderBookLevel(price=p, size=s) for p, s in asks),
            is_snapshot=True,
            sequence=seq,
        )
        for cb in self._callbacks.get(symbol, []):
            cb(delta)

    def push_delta(self, symbol: str, bids, asks, seq: int = 2):
        delta = OrderBookDelta(
            symbol=symbol,
            exchange_timestamp=time.time(),
            local_timestamp=time.time(),
            bids_delta=tuple(OrderBookLevel(price=p, size=s) for p, s in bids),
            asks_delta=tuple(OrderBookLevel(price=p, size=s) for p, s in asks),
            is_snapshot=False,
            sequence=seq,
        )
        for cb in self._callbacks.get(symbol, []):
            cb(delta)


class TestL1EndToEnd:
    @pytest.mark.asyncio
    async def test_tracker_okx_connector_redis_e2e(self):
        okx = OKXWebSocketConnector()
        assert isinstance(okx, IWebSocketConnector)

        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-USD", lambda msg: received.append(msg))

        tracker = HummingbotOrderBookTracker(okx, bus)
        okx._connected = True
        await tracker.subscribe_orderbook("BTC-USD")

        okx._handle_message({
            "arg": {"channel": "books5", "instId": "BTC-USD"},
            "data": [{
                "asks": [["50001.0", "0.8", "0", "1"]],
                "bids": [["50000.0", "1.5", "0", "2"]],
                "ts": str(int(time.time() * 1000)),
                "seqId": "1",
            }],
        })

        ob = tracker.get_orderbook("BTC-USD")
        assert ob is not None
        assert ob.symbol == "BTC-USD"
        assert len(received) >= 1

    @pytest.mark.asyncio
    async def test_tracker_deribit_connector_redis_e2e(self):
        deribit = DeribitWebSocketConnector()
        assert isinstance(deribit, IWebSocketConnector)

        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-PERP", lambda msg: received.append(msg))

        tracker = HummingbotOrderBookTracker(deribit, bus)
        deribit._connected = True
        await tracker.subscribe_orderbook("BTC-PERP")

        deribit._handle_message({
            "method": "subscription",
            "params": {
                "channel": "book.BTC-PERP.raw",
                "data": {
                    "bids": [{"price": 50000.0, "amount": 1.5}],
                    "asks": [{"price": 50001.0, "amount": 0.8}],
                    "timestamp": int(time.time() * 1000),
                    "change_id": 1,
                },
            },
        })

        ob = tracker.get_orderbook("BTC-PERP")
        assert ob is not None
        assert ob.symbol == "BTC-PERP"
        assert len(received) >= 1

    @pytest.mark.asyncio
    async def test_ws_push_to_redis_to_subscriber(self):
        ws = _MockWS()
        bus = _InMemoryFallback()
        downstream = []
        bus.subscribe("ob:ETH-USD", lambda msg: downstream.append(msg))

        tracker = HummingbotOrderBookTracker(ws, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("ETH-USD")

        ws.push_snapshot("ETH-USD", [(3000.0, 2.0)], [(3001.0, 1.0)], seq=1)
        ws.push_delta("ETH-USD", [(3000.0, 0.0)], [(3002.0, 4.0)], seq=2)

        assert len(downstream) >= 2
        ob = tracker.get_orderbook("ETH-USD")
        assert ob is not None
        assert len(ob.bids) == 0
        assert len(ob.asks) == 2


class TestL1IOKXExchangeAPICompat:
    def test_okx_ws_connector_has_required_ws_methods(self):
        from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
        okx = OKXWebSocketConnector()
        assert hasattr(okx, "connect")
        assert hasattr(okx, "disconnect")
        assert hasattr(okx, "is_connected")
        assert hasattr(okx, "subscribe_orderbook")
        assert hasattr(okx, "unsubscribe_orderbook")

    def test_deribit_ws_connector_has_required_ws_methods(self):
        deribit = DeribitWebSocketConnector()
        assert hasattr(deribit, "connect")
        assert hasattr(deribit, "disconnect")
        assert hasattr(deribit, "is_connected")
        assert hasattr(deribit, "subscribe_orderbook")
        assert hasattr(deribit, "unsubscribe_orderbook")


class TestL1RedisPrefixCompat:
    def test_ob_prefix_accepted(self):
        bus = _InMemoryFallback()
        bus.set("ob:BTC-USD:snapshot", {"bids": [[50000.0, 1.5]]})
        result = bus.get("ob:BTC-USD:snapshot")
        assert result is not None

    def test_existing_prefixes_still_work(self):
        bus = _InMemoryFallback()
        bus.set("hmm:state", {"regime": "bull"})
        assert bus.get("hmm:state") is not None
        bus.set("strategy:signal", {"action": "buy"})
        assert bus.get("strategy:signal") is not None
        bus.set("rl:update", {"param": 0.5})
        assert bus.get("rl:update") is not None