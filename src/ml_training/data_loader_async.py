import asyncio
from typing import Dict, Any, Optional

import ccxt.async_support as ccxt

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.collector_models import CollectorConfig

logger = setup_logger(__name__)


class AsyncCollectorSkeleton:
    def __init__(self, config: Optional[CollectorConfig] = None):
        self._config = config or CollectorConfig()
        self._exchanges: Dict[str, Any] = {}
        self._running = False

    async def start(self) -> None:
        for name in self._config.exchanges:
            if name == "deribit":
                self._exchanges[name] = ccxt.deribit()
            elif name == "binance":
                self._exchanges[name] = ccxt.binance()
        self._running = True
        logger.info("async_collector_started", exchanges=list(self._exchanges.keys()))

    async def stop(self) -> None:
        for name, exchange in self._exchanges.items():
            await exchange.close()
        self._exchanges.clear()
        self._running = False
        logger.info("async_collector_stopped")

    async def collect_ticker(self, exchange: str, symbol: str) -> Optional[Dict[str, Any]]:
        if exchange not in self._exchanges:
            logger.error("exchange_not_configured", exchange=exchange)
            return None
        try:
            ticker = await self._exchanges[exchange].fetch_ticker(symbol)
            return {
                "symbol": symbol,
                "exchange": exchange,
                "timestamp": ticker.get("timestamp", 0),
                "bid": ticker.get("bid"),
                "ask": ticker.get("ask"),
                "last": ticker.get("last"),
                "volume": ticker.get("baseVolume"),
            }
        except Exception as e:
            logger.error("ticker_fetch_failed", exchange=exchange, symbol=symbol, error=str(e))
            return None

    async def run_collection_loop(self, symbol: str = "BTC/USDT") -> None:
        await self.start()
        try:
            while self._running:
                for exchange_name in self._exchanges:
                    result = await self.collect_ticker(exchange_name, symbol)
                    if result:
                        logger.info("ticker_collected", **result)
                await asyncio.sleep(self._config.interval_hours * 3600)
        finally:
            await self.stop()