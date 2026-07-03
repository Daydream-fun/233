import asyncio
import time
from collections import defaultdict
from typing import Callable, Dict, List, Optional

import structlog

from src.infrastructure.redis_bus import IRedisStateBus
from src.layer1_ingestion.ws_connector import IWebSocketConnector
from src.models.market_data import OrderBookData, OrderBookDelta, OrderBookLevel

logger = structlog.get_logger(__name__)


class HummingbotOrderBookTracker:
    def __init__(
        self,
        ws_connector: IWebSocketConnector,
        redis_bus: IRedisStateBus,
    ):
        self._connector = ws_connector
        self._redis_bus = redis_bus
        self._orderbooks: Dict[str, OrderBookData] = {}
        self._last_sequence: Dict[str, int] = defaultdict(int)
        self._callbacks: Dict[str, List[Callable]] = defaultdict(list)
        self._running = False

    async def connect(self) -> None:
        await self._connector.connect()
        self._running = True
        logger.info("hummingbot_tracker_connected")

    async def disconnect(self) -> None:
        self._running = False
        await self._connector.disconnect()
        logger.info("hummingbot_tracker_disconnected")

    def is_connected(self) -> bool:
        return self._connector.is_connected()

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        self._connector.register_callback(symbol, self._on_orderbook_update)
        await self._connector.subscribe_orderbook(symbol, depth)
        logger.info("hummingbot_tracker_subscribed", symbol=symbol)

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        await self._connector.unsubscribe_orderbook(symbol)
        logger.info("hummingbot_tracker_unsubscribed", symbol=symbol)

    def _on_orderbook_update(self, delta: OrderBookDelta) -> None:
        symbol = delta.symbol
        self._last_sequence[symbol] = max(self._last_sequence[symbol], delta.sequence)

        if delta.is_snapshot:
            self._orderbooks[symbol] = OrderBookData(
                timestamp=delta.local_timestamp,
                symbol=symbol,
                bids=delta.bids_delta,
                asks=delta.asks_delta,
            )
        else:
            existing = self._orderbooks.get(symbol)
            if existing is not None:
                self._apply_delta(symbol, delta)

        delta_dict = {
            "symbol": delta.symbol,
            "exchange_timestamp": delta.exchange_timestamp,
            "local_timestamp": delta.local_timestamp,
            "is_snapshot": delta.is_snapshot,
            "sequence": delta.sequence,
            "bids_count": len(delta.bids_delta),
            "asks_count": len(delta.asks_delta),
        }
        self._redis_bus.publish(f"ob:{symbol}", delta_dict)

        for cb in self._callbacks.get(symbol, []):
            try:
                cb(delta)
            except Exception:
                pass

    def _apply_delta(self, symbol: str, delta: OrderBookDelta) -> None:
        existing = self._orderbooks.get(symbol)
        if existing is None:
            return

        bid_map = {level.price: level.size for level in existing.bids}
        for level in delta.bids_delta:
            if level.size == 0.0:
                bid_map.pop(level.price, None)
            else:
                bid_map[level.price] = level.size

        ask_map = {level.price: level.size for level in existing.asks}
        for level in delta.asks_delta:
            if level.size == 0.0:
                ask_map.pop(level.price, None)
            else:
                ask_map[level.price] = level.size

        sorted_bids = sorted(bid_map.items(), key=lambda x: -x[0])
        sorted_asks = sorted(ask_map.items(), key=lambda x: x[0])

        self._orderbooks[symbol] = OrderBookData(
            timestamp=delta.local_timestamp,
            symbol=symbol,
            bids=tuple(OrderBookLevel(price=p, size=s) for p, s in sorted_bids),
            asks=tuple(OrderBookLevel(price=p, size=s) for p, s in sorted_asks),
        )

    def get_orderbook(self, symbol: str) -> Optional[OrderBookData]:
        return self._orderbooks.get(symbol)

    def register_callback(self, symbol: str, callback: Callable[[OrderBookDelta], None]) -> None:
        self._callbacks[symbol].append(callback)