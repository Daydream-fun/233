import asyncio
import time
from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

import aiohttp
import structlog

from src.infrastructure.redis_bus import IRedisStateBus
from src.models.enums import DataQuality
from src.models.market_data import MarketDataPoint

logger = structlog.get_logger(__name__)


@runtime_checkable
class IMarketDataAPI(Protocol):

    async def fetch_all(self) -> MarketDataPoint: ...


class DataIngestor:

    def __init__(
        self,
        redis_bus: IRedisStateBus,
        spot_symbol: str = "BTC/USDT",
        okx_adapter: Optional[Any] = None,
        coinglass_api_key: str = "",
        coinglass_api_base: str = "https://open-api.coinglass.com",
        max_fetch_time_seconds: int = 5,
        retry_delays: Optional[List[int]] = None,
    ) -> None:
        self._redis_bus = redis_bus
        self._spot_symbol = spot_symbol
        self._okx_adapter = okx_adapter
        self._coinglass_api_key = coinglass_api_key
        self._coinglass_api_base = coinglass_api_base
        self._max_fetch_time_seconds = max_fetch_time_seconds
        self._retry_delays = retry_delays or [1, 2, 4]
        self._last_valid: Optional[MarketDataPoint] = None
        self._session: Optional[aiohttp.ClientSession] = None

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None

    async def _fetch_with_retry(
        self,
        fn,
        name: str,
    ) -> Optional[Any]:
        for attempt, delay in enumerate(self._retry_delays):
            try:
                result = await fn()
                return result
            except Exception as exc:
                logger.warning(
                    "ingestor.fetch_retry",
                    source=name,
                    attempt=attempt + 1,
                    max_attempts=len(self._retry_delays),
                    error=str(exc),
                )
                if attempt < len(self._retry_delays) - 1:
                    await asyncio.sleep(delay)
        logger.error("ingestor.fetch_exhausted", source=name)
        return None

    async def _fetch_spot_price(self) -> Optional[float]:
        if self._okx_adapter is None:
            return None
        try:
            exchange = await self._okx_adapter._ensure_exchange()
            ticker = await self._okx_adapter._rate_limited_call(
                lambda ex, **kw: ex.fetch_ticker(self._spot_symbol, **kw)
            )
            return float(ticker.get("last", 0.0) or 0.0)
        except Exception:
            return None

    async def _fetch_dvol(self) -> Optional[float]:
        if self._okx_adapter is None:
            return None
        try:
            return await self._okx_adapter.get_dvol("BTC-DVOL")
        except Exception:
            return None

    async def _fetch_25_delta_skew(self) -> Optional[float]:
        session = await self._ensure_session()
        headers = {}
        if self._coinglass_api_key:
            headers["coinglass-api-secret"] = self._coinglass_api_key
        try:
            url = f"{self._coinglass_api_base}/public/v2/options/openInterest/ohlcv?symbol=BTC&interval=0"
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=3)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    items = data.get("data", [])
                    if items and len(items) > 0:
                        return float(items[0].get("skew25Delta", 0.0) or 0.0)
            return None
        except Exception:
            return None

    async def _fetch_funding_rate(self) -> Optional[float]:
        if self._okx_adapter is None:
            return None
        try:
            exchange = await self._okx_adapter._ensure_exchange()
            funding = await self._okx_adapter._rate_limited_call(
                lambda ex, **kw: ex.fetch_funding_rate(self._spot_symbol, **kw)
            )
            return float(funding.get("fundingRate", 0.0) or 0.0)
        except Exception:
            return None

    async def _fetch_stablecoin_supply(self) -> Optional[float]:
        session = await self._ensure_session()
        try:
            url = "https://api.coingecko.com/api/v3/simple/price?ids=tether,usd-coin&vs_currencies=usd"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=3)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    usdt = float(data.get("tether", {}).get("usd", 0.0) or 0.0)
                    usdc = float(data.get("usd-coin", {}).get("usd", 0.0) or 0.0)
                    return usdt + usdc
            return None
        except Exception:
            return None

    async def fetch_all(self) -> MarketDataPoint:
        now = time.time()
        try:
            results = await asyncio.wait_for(
                asyncio.gather(
                    self._fetch_with_retry(self._fetch_spot_price, "spot_price"),
                    self._fetch_with_retry(self._fetch_dvol, "dvol"),
                    self._fetch_with_retry(self._fetch_25_delta_skew, "25_delta_skew"),
                    self._fetch_with_retry(self._fetch_funding_rate, "funding_rate"),
                    self._fetch_with_retry(self._fetch_stablecoin_supply, "stablecoin_supply"),
                    return_exceptions=True,
                ),
                timeout=self._max_fetch_time_seconds,
            )
        except asyncio.TimeoutError:
            logger.error("ingestor.fetch_all_timeout", timeout=self._max_fetch_time_seconds)
            results = [None] * 5

        spot_price = results[0] if not isinstance(results[0], Exception) else None
        dvol = results[1] if not isinstance(results[1], Exception) else None
        skew = results[2] if not isinstance(results[2], Exception) else None
        funding_rate = results[3] if not isinstance(results[3], Exception) else None
        stablecoin_supply = results[4] if not isinstance(results[4], Exception) else None

        failed_count = sum(1 for v in [spot_price, dvol, skew, funding_rate, stablecoin_supply] if v is None)

        if failed_count == 5:
            if self._last_valid is not None:
                logger.warning("ingestor.all_sources_failed_using_last_valid")
                degraded = MarketDataPoint(
                    timestamp=now,
                    symbol=self._spot_symbol,
                    price=self._last_valid.price,
                    volume=self._last_valid.volume,
                    bid=self._last_valid.bid,
                    ask=self._last_valid.ask,
                    funding_rate=self._last_valid.funding_rate,
                    data_quality=DataQuality.DEGRADED,
                )
                self._publish_to_redis(degraded)
                return degraded
            logger.error("ingestor.no_data_available")
            return MarketDataPoint(
                timestamp=now,
                symbol=self._spot_symbol,
                data_quality=DataQuality.EXPIRED,
            )

        quality = DataQuality.NORMAL if failed_count == 0 else DataQuality.DEGRADED
        price = spot_price if spot_price is not None else (self._last_valid.price if self._last_valid else 0.0)
        fr = funding_rate if funding_rate is not None else (self._last_valid.funding_rate if self._last_valid else 0.0)

        point = MarketDataPoint(
            timestamp=now,
            symbol=self._spot_symbol,
            price=price,
            funding_rate=fr,
            data_quality=quality,
        )
        self._last_valid = point
        self._publish_to_redis(point)
        return point

    def _publish_to_redis(self, point: MarketDataPoint) -> None:
        try:
            payload = {
                "schema_version": point.schema_version,
                "timestamp": point.timestamp,
                "symbol": point.symbol,
                "price": point.price,
                "volume": point.volume,
                "bid": point.bid,
                "ask": point.ask,
                "funding_rate": point.funding_rate,
                "data_quality": point.data_quality.value,
            }
            self._redis_bus.publish("hmm:market_data", payload)
            logger.debug("ingestor.published_to_redis", symbol=point.symbol, quality=point.data_quality.value)
        except Exception as exc:
            logger.error("ingestor.redis_publish_failed", error=str(exc))