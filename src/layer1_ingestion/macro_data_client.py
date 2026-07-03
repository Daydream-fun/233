import asyncio
import time
from typing import Any, Dict, List, Optional

import aiohttp
import structlog

from src.infrastructure.redis_bus import IRedisStateBus
from src.models.enums import DataQuality

logger = structlog.get_logger(__name__)

_FRED_SERIES = {
    "fed_balance_sheet": "WALCL",
    "treasury_10y_yield": "DGS10",
    "treasury_2y_yield": "DGS2",
    "treasury_3m_yield": "DTB3",
    "effective_fed_funds_rate": "DFF",
    "cpi_all_items": "CPIAUCSL",
    "m2_money_stock": "WM2NS",
}


class MacroDataClient:

    def __init__(
        self,
        redis_bus: IRedisStateBus,
        fred_api_key: str = "",
        fred_api_base: str = "https://api.stlouisfed.org/fred",
        retry_delays: Optional[List[int]] = None,
        request_timeout_seconds: int = 10,
    ) -> None:
        self._redis_bus = redis_bus
        self._fred_api_key = fred_api_key
        self._fred_api_base = fred_api_base
        self._retry_delays = retry_delays or [1, 2, 4]
        self._request_timeout = request_timeout_seconds
        self._session: Optional[aiohttp.ClientSession] = None
        self._last_valid: Dict[str, Dict[str, Any]] = {}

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
                    "macro.fetch_retry",
                    source=name,
                    attempt=attempt + 1,
                    max_attempts=len(self._retry_delays),
                    error=str(exc),
                )
                if attempt < len(self._retry_delays) - 1:
                    await asyncio.sleep(delay)
        logger.error("macro.fetch_exhausted", source=name)
        return None

    async def _fetch_fred_series(self, series_id: str) -> Optional[Dict[str, Any]]:
        session = await self._ensure_session()
        params = {
            "series_id": series_id,
            "api_key": self._fred_api_key,
            "file_type": "json",
            "sort_order": "desc",
            "limit": 1,
        }
        try:
            url = f"{self._fred_api_base}/series/observations"
            async with session.get(
                url,
                params=params,
                timeout=aiohttp.ClientTimeout(total=self._request_timeout),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    observations = data.get("observations", [])
                    if observations:
                        latest = observations[0]
                        value_str = latest.get("value", ".")
                        if value_str == ".":
                            return None
                        return {
                            "series_id": series_id,
                            "value": float(value_str),
                            "date": latest.get("date", ""),
                            "timestamp": time.time(),
                        }
                return None
        except Exception:
            return None

    async def fetch_all(self) -> Dict[str, Dict[str, Any]]:
        now = time.time()
        tasks = {}
        for name, series_id in _FRED_SERIES.items():
            tasks[name] = self._fetch_with_retry(
                lambda sid=series_id: self._fetch_fred_series(sid),
                name=name,
            )

        results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        names = list(tasks.keys())

        output: Dict[str, Dict[str, Any]] = {}
        all_failed = True

        for i, result in enumerate(results):
            name = names[i]
            if isinstance(result, Exception) or result is None:
                if name in self._last_valid:
                    last = self._last_valid[name]
                    last["data_quality"] = DataQuality.DEGRADED.value
                    output[name] = last
                    logger.warning("macro.using_degraded_data", series=name)
                else:
                    output[name] = {
                        "series_id": _FRED_SERIES[name],
                        "value": 0.0,
                        "date": "",
                        "timestamp": now,
                        "data_quality": DataQuality.EXPIRED.value,
                    }
            else:
                result["data_quality"] = DataQuality.NORMAL.value
                output[name] = result
                self._last_valid[name] = result
                all_failed = False

        self._publish_to_redis(output)
        return output

    async def fetch_yield_curve_spread(self) -> Optional[float]:
        data = await self.fetch_all()
        ten_y = data.get("treasury_10y_yield", {}).get("value")
        two_y = data.get("treasury_2y_yield", {}).get("value")
        if ten_y is not None and two_y is not None:
            return ten_y - two_y
        return None

    def _publish_to_redis(self, data: Dict[str, Dict[str, Any]]) -> None:
        try:
            self._redis_bus.publish("hmm:macro_data", data)
            logger.debug("macro.published_to_redis", series_count=len(data))
        except Exception as exc:
            logger.error("macro.redis_publish_failed", error=str(exc))