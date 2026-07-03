import asyncio
import time
from typing import Callable, Dict, List
from unittest.mock import MagicMock

import pytest

from src.infrastructure.redis_bus import _InMemoryFallback
from src.layer1_ingestion.hummingbot_adapter import HummingbotOrderBookTracker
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


class TestOrderBookRedisPublish:
    @pytest.mark.asyncio
    async def test_snapshot_published_to_ob_channel(self):
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-USD", lambda msg: received.append(msg))

        ws = _MockWS()
        tracker = HummingbotOrderBookTracker(ws, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        ws.push_snapshot("BTC-USD", [(50000.0, 1.5)], [(50001.0, 0.8)], seq=1)

        assert len(received) >= 1
        msg = received[-1]
        if isinstance(msg, dict) and "payload" in msg:
            msg = msg["payload"]
        assert msg["symbol"] == "BTC-USD"
        assert msg["is_snapshot"] is True
        assert msg["bids_count"] == 1
        assert msg["asks_count"] == 1

    @pytest.mark.asyncio
    async def test_delta_published_to_ob_channel(self):
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:ETH-USD", lambda msg: received.append(msg))

        ws = _MockWS()
        tracker = HummingbotOrderBookTracker(ws, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("ETH-USD")

        ws.push_snapshot("ETH-USD", [(3000.0, 2.0)], [(3001.0, 1.0)], seq=1)
        ws.push_delta("ETH-USD", [(3000.0, 0.0)], [(3002.0, 4.0)], seq=2)

        assert len(received) >= 2
        delta_msg = received[-1]
        if isinstance(delta_msg, dict) and "payload" in delta_msg:
            delta_msg = delta_msg["payload"]
        assert delta_msg["is_snapshot"] is False


class TestOrderBookRedisSubscribe:
    @pytest.mark.asyncio
    async def test_subscriber_receives_orderbook_updates(self):
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-USD", lambda msg: received.append(msg))

        ws = _MockWS()
        tracker = HummingbotOrderBookTracker(ws, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        ws.push_snapshot("BTC-USD", [(50000.0, 1.5)], [(50001.0, 0.8)], seq=1)

        assert len(received) >= 1

    @pytest.mark.asyncio
    async def test_multiple_subscribers(self):
        bus = _InMemoryFallback()
        received_a = []
        received_b = []
        bus.subscribe("ob:BTC-USD", lambda msg: received_a.append(msg))
        bus.subscribe("ob:BTC-USD", lambda msg: received_b.append(msg))

        ws = _MockWS()
        tracker = HummingbotOrderBookTracker(ws, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        ws.push_snapshot("BTC-USD", [(50000.0, 1.5)], [(50001.0, 0.8)], seq=1)

        assert len(received_a) >= 1
        assert len(received_b) >= 1


class TestOrderBookRedisBatchPublish:
    def test_publish_batch_performance(self):
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-USD", lambda msg: received.append(msg))

        messages = [{"symbol": "BTC-USD", "seq": i} for i in range(1000)]

        start = time.perf_counter()
        bus.publish_batch("ob:BTC-USD", messages)
        elapsed = time.perf_counter() - start

        assert len(received) == 1000
        assert elapsed < 0.5, f"1000 batch publish took {elapsed:.3f}s"


class TestOrderBookRedisFallback:
    def test_in_memory_fallback_stores_and_retrieves(self):
        bus = _InMemoryFallback()
        bus.set("ob:BTC-USD:snapshot", {"bids": [[50000.0, 1.5]]})
        result = bus.get("ob:BTC-USD:snapshot")
        assert result is not None

    def test_in_memory_fallback_ttl_expiry(self):
        bus = _InMemoryFallback()
        bus.set("ob:BTC-USD:snapshot", {"data": "test"}, ttl_seconds=1)
        import time
        time.sleep(1.1)
        result = bus.get("ob:BTC-USD:snapshot")
        assert result is None

    def test_in_memory_fallback_missing_key(self):
        bus = _InMemoryFallback()
        result = bus.get("ob:BTC-USD:nonexistent")
        assert result is None