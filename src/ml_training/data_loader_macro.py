import asyncio
import time
from typing import Dict, Any, Optional

import aiohttp
import polars as pl

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.data_models import DataResult, DataQuality

logger = setup_logger(__name__)

_RETRY_DELAYS = [1, 2, 4]


class MacroFeatureCollector:
    def __init__(self):
        self._last_valid: Dict[str, DataResult] = {}

    async def fetch_stablecoin_mcap(self) -> DataResult:
        url = "https://api.llama.fi/stablecoins"
        return await self._fetch_with_retry("stablecoin_mcap", url, self._parse_stablecoin)

    async def fetch_treasury_yield(self) -> DataResult:
        try:
            import pandas_datareader.data as web
            df = web.DataReader("DGS10", "fred")
            if df.empty:
                return self._degraded_result("dgs10")
            value = float(df.iloc[-1]["DGS10"])
            return DataResult(value=value, quality=DataQuality.NORMAL, source="fred", fetch_timestamp=time.time())
        except Exception as e:
            return self._fallback("dgs10", str(e))

    async def fetch_funding_rate_oi(self, csv_path: Optional[str] = None) -> DataResult:
        if csv_path is None:
            return self._degraded_result("funding_rate_oi")
        try:
            df = pl.read_csv(csv_path)
            if "funding_rate" in df.columns and len(df) > 0:
                value = float(df["funding_rate"][-1])
                return DataResult(value=value, quality=DataQuality.NORMAL, source="coinglass_csv", fetch_timestamp=time.time())
            return self._degraded_result("funding_rate_oi")
        except Exception as e:
            return self._fallback("funding_rate_oi", str(e))

    async def fetch_market_sentiment(self, tickers: str = "^GSPC ^VIX") -> DataResult:
        try:
            import yfinance as yf
            data = yf.download(tickers, period="5d")
            if data.empty:
                return self._degraded_result("market_sentiment")
            close = data["Close"]
            if "^VIX" in close.columns and len(close) > 0:
                vix_val = float(close["^VIX"].iloc[-1])
                return DataResult(value=vix_val, quality=DataQuality.NORMAL, source="yfinance", fetch_timestamp=time.time())
            return self._degraded_result("market_sentiment")
        except Exception as e:
            return self._fallback("market_sentiment", str(e))

    async def fetch_all(self, coinglass_csv: Optional[str] = None) -> Dict[str, DataResult]:
        results = await asyncio.gather(
            self.fetch_stablecoin_mcap(),
            self.fetch_treasury_yield(),
            self.fetch_funding_rate_oi(coinglass_csv),
            self.fetch_market_sentiment(),
        )
        return {"stablecoin_mcap": results[0], "dgs10": results[1], "funding_rate_oi": results[2], "market_sentiment": results[3]}

    async def _fetch_with_retry(self, key: str, url: str, parser) -> DataResult:
        for delay in _RETRY_DELAYS:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            return parser(data)
                await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)
        return self._fallback(key, "all_retries_failed")

    def _parse_stablecoin(self, data: Dict[str, Any]) -> DataResult:
        try:
            total_mcap = float(data.get("totalMcap", 0))
            return DataResult(value=total_mcap, quality=DataQuality.NORMAL, source="defillama", fetch_timestamp=time.time())
        except Exception:
            return self._degraded_result("stablecoin_mcap")

    def _fallback(self, key: str, error: str) -> DataResult:
        if key in self._last_valid:
            prev = self._last_valid[key]
            logger.warn("macro_fallback", key=key, error=error)
            return DataResult(value=prev.value, quality=DataQuality.DEGRADED, source=prev.source, fetch_timestamp=time.time(), error_message=error)
        return DataResult(value=0.0, quality=DataQuality.MISSING, source="", fetch_timestamp=time.time(), error_message=error)

    def _degraded_result(self, key: str) -> DataResult:
        return self._fallback(key, "no_data_available")