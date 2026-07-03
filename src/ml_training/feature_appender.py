import asyncio
import os
import time
from datetime import datetime
from typing import Dict, Optional, Any, List
from concurrent.futures import ThreadPoolExecutor

import requests
import polars as pl

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.degradation_store import DegradationEventStore
from src.ml_training.models.data_models import DataResult, DataQuality
from src.ml_training.models.rolling_etl_models import (
    AppendResult,
    MonthlyFeatureMatrix,
    DegradationEvent,
    DegradationReason,
    RollingETLConfig,
)
from src.ml_training.static_macro_injector import StaticMacroInjector
from src.ml_training.feature_matrix_validator import FeatureMatrixValidator

logger = setup_logger(__name__)

_RETRY_DELAYS = [2, 4, 8]


class MacroFeatureCollector:
    def __init__(
        self,
        config: Optional[RollingETLConfig] = None,
        degradation_store: Optional[DegradationEventStore] = None,
    ):
        self._config = config or RollingETLConfig()
        self._degradation_store = degradation_store
        self._last_valid: Dict[str, DataResult] = {}
        self._session = requests.Session()
        self._executor = ThreadPoolExecutor(max_workers=4)

    async def fetch_stablecoin_mcap(
        self, month_start: str, month_end: str
    ) -> DataResult:
        for attempt in range(3):
            try:
                loop = asyncio.get_event_loop()
                data = await loop.run_in_executor(
                    self._executor,
                    lambda: self._session.get(
                        "https://api.llama.fi/v2/historicalChainTvl",
                        timeout=30,
                    ).json() if self._session.get("https://api.llama.fi/v2/historicalChainTvl", timeout=30).status_code == 200 else None,
                )
                if data is not None:
                    mcap = self._parse_defillama_tvl(data, month_start, month_end)
                    if mcap is not None:
                        result = DataResult(
                            value=mcap,
                            quality=DataQuality.NORMAL,
                            source="defillama",
                            fetch_timestamp=time.time(),
                        )
                        self._last_valid["stablecoin_mcap"] = result
                        return result
            except Exception as e:
                logger.warn("defillama_fetch_failed", attempt=attempt + 1, error=str(e))
                if attempt < 2:
                    await asyncio.sleep(_RETRY_DELAYS[attempt])

        return await self._fetch_coingecko(month_start, month_end)

    async def _fetch_coingecko(
        self, month_start: str, month_end: str
    ) -> DataResult:
        logger.warn("defillama_unavailable_fallback_coingecko", month=month_start)
        self._record_degradation("api_unavailable", month_start, "coingecko")

        for attempt in range(3):
            try:
                loop = asyncio.get_event_loop()
                usdt_mcap = await loop.run_in_executor(
                    self._executor, lambda: self._fetch_coingecko_coin_sync("tether", month_start, month_end)
                )
                usdc_mcap = await loop.run_in_executor(
                    self._executor, lambda: self._fetch_coingecko_coin_sync("usd-coin", month_start, month_end)
                )
                if usdt_mcap is not None and usdc_mcap is not None:
                    combined = usdt_mcap + usdc_mcap
                    result = DataResult(
                        value=combined,
                        quality=DataQuality.DEGRADED,
                        source="coingecko",
                        fetch_timestamp=time.time(),
                    )
                    self._last_valid["stablecoin_mcap"] = result
                    return result
            except Exception as e:
                logger.warn("coingecko_fetch_failed", attempt=attempt + 1, error=str(e))
                if attempt < 2:
                    await asyncio.sleep(_RETRY_DELAYS[attempt])

        return self._use_last_valid("stablecoin_mcap", month_start)

    def _fetch_coingecko_coin_sync(
        self, coin_id: str, month_start: str, month_end: str
    ) -> Optional[float]:
        url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"
        params = {"vs_currency": "usd", "from": self._date_to_ts(month_start), "to": self._date_to_ts(month_end)}
        try:
            resp = self._session.get(url, params=params, timeout=30)
            if resp.status_code == 200:
                data = resp.json()
                mcap_list = data.get("market_caps", [])
                if mcap_list:
                    return float(mcap_list[-1][1])
        except Exception:
            pass
        return None

    async def fetch_treasury_yield(self) -> DataResult:
        try:
            import pandas_datareader.data as web
            loop = asyncio.get_event_loop()
            df = await loop.run_in_executor(self._executor, lambda: web.DataReader("DGS10", "fred"))
            if df.empty:
                return self._use_last_valid("dgs10", "")
            value = float(df.iloc[-1]["DGS10"])
            result = DataResult(value=value, quality=DataQuality.NORMAL, source="fred", fetch_timestamp=time.time())
            self._last_valid["dgs10"] = result
            return result
        except Exception:
            return self._use_last_valid("dgs10", "")

    async def fetch_funding_rate_oi(
        self, csv_path: Optional[str] = None
    ) -> DataResult:
        if csv_path is None:
            return self._use_last_valid("funding_rate_oi", "")
        try:
            df = pl.read_csv(csv_path)
            if "funding_rate" in df.columns and len(df) > 0:
                value = float(df["funding_rate"][-1])
                result = DataResult(
                    value=value,
                    quality=DataQuality.NORMAL,
                    source="coinglass_csv",
                    fetch_timestamp=time.time(),
                )
                self._last_valid["funding_rate_oi"] = result
                return result
            return self._use_last_valid("funding_rate_oi", "")
        except Exception as e:
            logger.warn("coinglass_parse_failed", error=str(e))
            return self._use_last_valid("funding_rate_oi", "")

    async def fetch_market_sentiment(self, tickers: str = "^GSPC ^VIX") -> DataResult:
        try:
            import yfinance as yf
            loop = asyncio.get_event_loop()
            data = await loop.run_in_executor(self._executor, lambda: yf.download(tickers, period="5d"))
            if data.empty:
                return self._use_last_valid("market_sentiment", "")
            close = data["Close"]
            if "^VIX" in close.columns and len(close) > 0:
                vix_val = float(close["^VIX"].iloc[-1])
                result = DataResult(value=vix_val, quality=DataQuality.NORMAL, source="yfinance", fetch_timestamp=time.time())
                self._last_valid["market_sentiment"] = result
                return result
            return self._use_last_valid("market_sentiment", "")
        except Exception:
            return self._use_last_valid("market_sentiment", "")

    async def fetch_all(
        self,
        month: str,
        coinglass_csv: Optional[str] = None,
    ) -> Dict[str, DataResult]:
        month_start = f"{month}-01"
        month_end_dt = datetime.strptime(month_start, "%Y-%m-%d")
        if month_end_dt.month == 12:
            next_month = datetime(month_end_dt.year + 1, 1, 1)
        else:
            next_month = datetime(month_end_dt.year, month_end_dt.month + 1, 1)
        month_end = next_month.strftime("%Y-%m-%d")

        results = await asyncio.gather(
            self.fetch_stablecoin_mcap(month_start, month_end),
            self.fetch_treasury_yield(),
            self.fetch_funding_rate_oi(coinglass_csv),
            self.fetch_market_sentiment(),
        )
        return {
            "stablecoin_mcap": results[0],
            "dgs10": results[1],
            "funding_rate_oi": results[2],
            "market_sentiment": results[3],
        }

    def _use_last_valid(self, key: str, month: str) -> DataResult:
        if key in self._last_valid:
            prev = self._last_valid[key]
            self._record_degradation("last_valid_value", month, "last_valid")
            return DataResult(
                value=prev.value,
                quality=DataQuality.DEGRADED,
                source=prev.source,
                fetch_timestamp=time.time(),
                error_message="using_last_valid_value",
            )
        return DataResult(
            value=0.0,
            quality=DataQuality.MISSING,
            source="",
            fetch_timestamp=time.time(),
            error_message="no_data_available",
        )

    def _parse_defillama_tvl(
        self, data: Any, month_start: str, month_end: str
    ) -> Optional[float]:
        try:
            if not isinstance(data, list) or not data:
                return None
            start_ts = self._date_to_ts(month_start)
            end_ts = self._date_to_ts(month_end)
            for item in data:
                if isinstance(item, dict):
                    ts = item.get("date", 0)
                    if start_ts <= ts <= end_ts:
                        tvl = item.get("tvl", 0)
                        if tvl and tvl > 0:
                            return float(tvl)
            if data:
                last = data[-1] if isinstance(data[-1], dict) else {}
                tvl = last.get("tvl", 0)
                return float(tvl) if tvl and tvl > 0 else None
            return None
        except Exception:
            return None

    @staticmethod
    def _date_to_ts(date_str: str) -> int:
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            return int(dt.timestamp())
        except ValueError:
            return 0

    def _record_degradation(
        self, reason: str, month: str, fallback_source: str
    ) -> None:
        if self._degradation_store is not None:
            event = DegradationEvent(
                trigger_time=datetime.utcnow().isoformat(),
                reason=DegradationReason(reason),
                affected_months=(month[:7],) if month else (),
                fallback_source=fallback_source,
            )
            self._degradation_store.record_event(event)


def align_option_macro_features(
    option_features: MonthlyFeatureMatrix,
    macro_results: Dict[str, DataResult],
) -> pl.DataFrame:
    dates = list(option_features.dates)
    if not dates:
        return pl.DataFrame()

    opt_df = pl.DataFrame(
        {
            "date": dates,
            "30D_ATM_IV": list(option_features.thirty_d_atm_iv),
            "25_Delta_Skew": list(option_features.twenty_five_delta_skew),
            "25_Delta_Skew_interpolated": list(
                option_features.twenty_five_delta_skew_interpolated
            ),
        }
    )

    macro_cols = {
        "stablecoin_mcap": macro_results.get("stablecoin_mcap"),
        "dgs10": macro_results.get("dgs10"),
        "funding_rate": macro_results.get("funding_rate_oi"),
        "oi": macro_results.get("funding_rate_oi"),
        "spx": macro_results.get("market_sentiment"),
        "vix": macro_results.get("market_sentiment"),
    }

    macro_data = {"date": dates}
    for col_name, data_result in macro_cols.items():
        if data_result is not None and data_result.value is not None:
            macro_data[col_name] = [data_result.value] * len(dates)
        else:
            macro_data[col_name] = [None] * len(dates)

    macro_df = pl.DataFrame(macro_data)

    aligned = opt_df.join(macro_df, on="date", how="left")

    fill_cols = ["stablecoin_mcap", "dgs10", "funding_rate", "oi", "spx", "vix"]
    for col in fill_cols:
        if col in aligned.columns:
            aligned = aligned.with_columns(
                pl.col(col).forward_fill().alias(col)
            )

    return aligned


class FeatureAppender:
    def __init__(
        self,
        config: Optional[RollingETLConfig] = None,
        macro_collector: Optional[MacroFeatureCollector] = None,
        degradation_store: Optional[DegradationEventStore] = None,
        static_macro_injector: Optional[StaticMacroInjector] = None,
        feature_matrix_validator: Optional[FeatureMatrixValidator] = None,
    ):
        self._config = config or RollingETLConfig()
        self._macro_collector = macro_collector or MacroFeatureCollector(
            config=self._config, degradation_store=degradation_store
        )
        self._macro_injector = static_macro_injector or StaticMacroInjector(
            macro_dir=self._config.macro_data_dir,
            join_asof_tolerance=self._config.join_asof_tolerance,
        )
        self._validator = feature_matrix_validator or FeatureMatrixValidator()

    async def append_features(
        self, month: str, monthly_features: MonthlyFeatureMatrix
    ) -> AppendResult:
        aligned = self._macro_injector.inject(monthly_features)

        if self._config.health_check_enabled:
            self._validator.validate_feature_matrix(aligned)

        if len(aligned) == 0:
            return AppendResult(success=False, rows_written=0)

        parquet_path = self._config.parquet_path

        try:
            if not os.path.exists(parquet_path):
                aligned.write_parquet(parquet_path)
                logger.info(
                    "feature_lake_created",
                    path=parquet_path,
                    rows=aligned.height,
                )
            else:
                existing = pl.read_parquet(parquet_path)
                combined = pl.concat([existing, aligned], how="diagonal_relaxed")
                combined.write_parquet(parquet_path)
                logger.info(
                    "feature_appended",
                    month=month,
                    new_rows=aligned.height,
                    total_rows=combined.height,
                )
        except Exception as e:
            fallback_path = f"avv_features_{month}.parquet"
            try:
                aligned.write_parquet(fallback_path)
            except Exception:
                pass
            logger.error(
                "feature_append_failed",
                month=month,
                fallback_path=fallback_path,
                error=str(e),
            )
            return AppendResult(success=False, rows_written=0, fallback_path=fallback_path)

        return AppendResult(success=True, rows_written=aligned.height)