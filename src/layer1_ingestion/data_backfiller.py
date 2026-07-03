from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, List, Optional

import structlog

from src.layer1_ingestion.data_quality_validator import DataQualityValidator

logger = structlog.get_logger(__name__)


class DataBackfiller:

    def __init__(
        self,
        okx_adapter=None,
        redis_bus=None,
        rate_limit_per_2s: int = 20,
    ) -> None:
        self._okx_adapter = okx_adapter
        self._redis_bus = redis_bus
        self._rate_limit_per_2s = rate_limit_per_2s
        self._validator = DataQualityValidator(redis_bus=redis_bus)
        self._request_timestamps: List[float] = []

    def detect_gaps(
        self,
        symbol: str,
        timestamps: List[float],
        expected_interval: float = 1.0,
        gap_threshold: int = 3,
    ) -> List[Dict[str, Any]]:
        if len(timestamps) < 2:
            return []

        sorted_ts = sorted(timestamps)
        gaps = []
        for i in range(1, len(sorted_ts)):
            gap = sorted_ts[i] - sorted_ts[i - 1]
            if gap > expected_interval * gap_threshold:
                gaps.append({
                    "symbol": symbol,
                    "start": sorted_ts[i - 1],
                    "end": sorted_ts[i],
                    "missing_count": int(gap / expected_interval) - 1,
                })
        return gaps

    async def detect_and_fill_gaps(
        self,
        symbol: str,
        timestamps: List[float],
        expected_interval: float = 1.0,
        gap_threshold: int = 3,
    ) -> Dict[str, Any]:
        gaps = self.detect_gaps(symbol, timestamps, expected_interval, gap_threshold)
        if not gaps:
            return {"gaps_detected": 0, "filled": 0, "rejected": 0}

        total_filled = 0
        total_rejected = 0
        for gap in gaps:
            result = await self.backfill(symbol, gap["start"], gap["end"])
            total_filled += result.get("filled", 0)
            total_rejected += result.get("rejected", 0)

        return {
            "gaps_detected": len(gaps),
            "filled": total_filled,
            "rejected": total_rejected,
        }

    async def backfill(
        self,
        symbol: str,
        start_time: float,
        end_time: float,
    ) -> Dict[str, Any]:
        if self._okx_adapter is None:
            logger.warning("data_backfiller.no_adapter")
            return {"filled": 0, "rejected": 0, "error": "no okx_adapter"}

        await self._rate_limit_wait()

        try:
            klines = await self._okx_adapter.get_klines(
                symbol=symbol,
                start_time=start_time,
                end_time=end_time,
            )
        except Exception as exc:
            logger.error("data_backfiller.fetch_failed", error=str(exc))
            return {"filled": 0, "rejected": 0, "error": str(exc)}

        filled = 0
        rejected = 0
        for kline in klines:
            data_point = {
                "timestamp": kline.get("timestamp", 0),
                "price": kline.get("close", 0),
                "open": kline.get("open", 0),
                "high": kline.get("high", 0),
                "low": kline.get("low", 0),
                "volume": kline.get("volume", 0),
            }
            result = self._validator.validate(data_point)
            if result.is_valid:
                if self._redis_bus:
                    try:
                        self._redis_bus.publish("hmm:market_data", data_point)
                    except Exception:
                        pass
                filled += 1
            else:
                rejected += 1

        logger.info("data_backfiller.completed", symbol=symbol, filled=filled, rejected=rejected)
        return {"filled": filled, "rejected": rejected}

    async def _rate_limit_wait(self) -> None:
        now = time.time()
        self._request_timestamps = [t for t in self._request_timestamps if now - t < 2.0]
        if len(self._request_timestamps) >= self._rate_limit_per_2s:
            sleep_time = 2.0 - (now - self._request_timestamps[0])
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
        self._request_timestamps.append(time.time())