import asyncio
import time
from typing import Callable, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.redis_bus import _InMemoryFallback
from src.layer1_ingestion.hummingbot_adapter import HummingbotOrderBookTracker
from src.layer1_ingestion.ws_connector import IWebSocketConnector
from src.models.market_data import OrderBookData, OrderBookDelta, OrderBookLevel


class MockWebSocketConnector:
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

    def simulate_snapshot(self, symbol: str, bids, asks, seq: int = 1):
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

    def simulate_delta(self, symbol: str, bids, asks, seq: int = 2):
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


class TestIWebSocketConnectorProtocol:
    def test_mock_satisfies_protocol(self):
        mock = MockWebSocketConnector()
        assert isinstance(mock, IWebSocketConnector)

    def test_protocol_has_required_methods(self):
        required = ["connect", "disconnect", "is_connected",
                     "subscribe_orderbook", "unsubscribe_orderbook",
                     "register_callback"]
        for name in required:
            assert hasattr(IWebSocketConnector, name) or name in dir(IWebSocketConnector)


class TestHummingbotOrderBookTrackerConnect:
    @pytest.mark.asyncio
    async def test_connect_delegates_to_connector(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        assert not tracker.is_connected()
        await tracker.connect()
        assert tracker.is_connected()

    @pytest.mark.asyncio
    async def test_disconnect_delegates_to_connector(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.disconnect()
        assert not tracker.is_connected()


class TestHummingbotOrderBookTrackerSubscribe:
    @pytest.mark.asyncio
    async def test_subscribe_registers_callback_and_subscribes(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD", depth=25)
        assert "BTC-USD" in connector._subscriptions
        assert "BTC-USD" in connector._callbacks

    @pytest.mark.asyncio
    async def test_unsubscribe_removes_subscription(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")
        await tracker.unsubscribe_orderbook("BTC-USD")
        assert "BTC-USD" not in connector._subscriptions


class TestHummingbotOrderBookTrackerSnapshot:
    @pytest.mark.asyncio
    async def test_snapshot_creates_orderbook(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.5), (49999.0, 2.0)],
                                    [(50001.0, 0.8), (50002.0, 1.2)], seq=1)

        ob = tracker.get_orderbook("BTC-USD")
        assert ob is not None
        assert ob.symbol == "BTC-USD"
        assert len(ob.bids) == 2
        assert len(ob.asks) == 2
        assert ob.bids[0].price == 50000.0
        assert ob.asks[0].price == 50001.0

    @pytest.mark.asyncio
    async def test_delta_merges_into_orderbook(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.5), (49999.0, 2.0)],
                                    [(50001.0, 0.8)], seq=1)

        connector.simulate_delta("BTC-USD", [(49999.0, 0.0)], [(50002.0, 3.0)], seq=2)

        ob = tracker.get_orderbook("BTC-USD")
        assert ob is not None
        assert len(ob.bids) == 1
        assert ob.bids[0].price == 50000.0
        assert len(ob.asks) == 2
        assert ob.asks[1].price == 50002.0
        assert ob.asks[1].size == 3.0

    @pytest.mark.asyncio
    async def test_delta_update_price_level(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.5)],
                                    [(50001.0, 0.8)], seq=1)

        connector.simulate_delta("BTC-USD", [(50000.0, 5.0)], [], seq=2)

        ob = tracker.get_orderbook("BTC-USD")
        assert ob is not None
        assert ob.bids[0].size == 5.0


class TestHummingbotOrderBookTrackerRedis:
    @pytest.mark.asyncio
    async def test_snapshot_publishes_to_redis(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:BTC-USD", lambda msg: received.append(msg))

        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.5)],
                                    [(50001.0, 0.8)], seq=1)

        assert len(received) >= 1
        msg = received[-1]
        if isinstance(msg, dict) and "payload" in msg:
            msg = msg["payload"]
        assert msg["symbol"] == "BTC-USD"
        assert msg["is_snapshot"] is True

    @pytest.mark.asyncio
    async def test_delta_publishes_to_redis(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        received = []
        bus.subscribe("ob:ETH-USD", lambda msg: received.append(msg))

        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("ETH-USD")

        connector.simulate_snapshot("ETH-USD", [(3000.0, 2.0)],
                                    [(3001.0, 1.0)], seq=1)
        connector.simulate_delta("ETH-USD", [(3000.0, 0.0)], [(3002.0, 4.0)], seq=2)

        assert len(received) >= 2
        delta_msg = received[-1]
        if isinstance(delta_msg, dict) and "payload" in delta_msg:
            delta_msg = delta_msg["payload"]
        assert delta_msg["is_snapshot"] is False


class TestHummingbotOrderBookTrackerCallback:
    @pytest.mark.asyncio
    async def test_user_callback_receives_delta(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        received_deltas = []
        tracker.register_callback("BTC-USD", received_deltas.append)

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.5)],
                                    [(50001.0, 0.8)], seq=1)

        assert len(received_deltas) == 1
        assert received_deltas[0].symbol == "BTC-USD"
        assert received_deltas[0].is_snapshot is True


class TestHummingbotOrderBookTrackerSequence:
    @pytest.mark.asyncio
    async def test_sequence_tracking(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.0)],
                                    [(50001.0, 1.0)], seq=5)
        connector.simulate_delta("BTC-USD", [(50000.0, 2.0)], [], seq=10)

        assert tracker._last_sequence["BTC-USD"] == 10


class TestHummingbotOrderBookTrackerHighFrequency:
    @pytest.mark.asyncio
    async def test_high_frequency_1000_updates(self):
        connector = MockWebSocketConnector()
        bus = _InMemoryFallback()
        tracker = HummingbotOrderBookTracker(connector, bus)
        await tracker.connect()
        await tracker.subscribe_orderbook("BTC-USD")

        connector.simulate_snapshot("BTC-USD", [(50000.0, 1.0)],
                                    [(50001.0, 1.0)], seq=0)

        start = time.perf_counter()
        for i in range(1000):
            connector.simulate_delta("BTC-USD", [(50000.0, float(i + 1))], [], seq=i + 1)
        elapsed = time.perf_counter() - start

        ob = tracker.get_orderbook("BTC-USD")
        assert ob is not None
        assert ob.bids[0].size == 1000.0
        assert elapsed < 2.0, f"1000 updates took {elapsed:.3f}s, expected < 2s"