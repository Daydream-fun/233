import math
from typing import List, Optional, Tuple

import polars as pl
import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.data_loader_iv_solver import IVSolver
from src.ml_training.models.data_models import IVResult

logger = setup_logger(__name__)

_ATM_DTE_TOLERANCE = 5
_ATM_DELTA_TARGET = 0.50
_DELTA_PUT_TARGET = -0.25
_DELTA_CALL_TARGET = 0.25


class FeatureExtractor:
    def __init__(self, iv_solver: Optional[IVSolver] = None):
        self._iv_solver = iv_solver or IVSolver()

    def extract_daily_features(self, ticks_df: pl.DataFrame, risk_free_rate: float = 0.05) -> pl.DataFrame:
        if len(ticks_df) == 0:
            return pl.DataFrame(schema={"date": pl.Utf8, "atm_iv_30d": pl.Float64, "delta_skew_25": pl.Float64})

        if "dte" not in ticks_df.columns:
            ticks_df = ticks_df.with_columns(
                ((pl.col("expiry_ts") - pl.col("timestamp")) / 86400.0).cast(pl.Int32).alias("dte")
            )
        if "date" not in ticks_df.columns:
            ticks_df = ticks_df.with_columns(
                (pl.col("timestamp") * 1000).cast(pl.Datetime("ms")).cast(pl.Date).cast(pl.Utf8).alias("date")
            )

        dates = ticks_df.select("date").unique().sort("date").to_series().to_list()
        results = []
        for date in dates:
            day_df = ticks_df.filter(pl.col("date") == date)
            atm_iv = self._extract_atm_iv(day_df, risk_free_rate)
            skew = self._extract_delta_skew(day_df, risk_free_rate)
            results.append({"date": date, "atm_iv_30d": atm_iv, "delta_skew_25": skew})
        return pl.DataFrame(results)

    def _extract_atm_iv(self, day_df: pl.DataFrame, r: float) -> float:
        candidates = day_df.filter(
            (pl.col("dte") >= 30 - _ATM_DTE_TOLERANCE) & (pl.col("dte") <= 30 + _ATM_DTE_TOLERANCE)
        )
        if len(candidates) == 0:
            logger.warn("no_30d_options", date=str(day_df["date"][0]) if len(day_df) > 0 else "")
            return float("nan")
        ivs = []
        for row in candidates.iter_rows(named=True):
            mid_price = (row.get("best_bid", 0.0) + row.get("best_ask", 0.0)) / 2.0
            if mid_price <= 0.0:
                continue
            S = row.get("underlying_price", 0.0)
            K = row.get("strike", 0.0)
            T = max(row.get("dte", 0), 1) / 365.0
            otype = row.get("option_type", "call")
            iv = self._iv_solver.solve_iv(S, K, T, r, mid_price, otype)
            if iv is not None and not math.isnan(iv):
                delta = self._compute_delta(S, K, T, r, iv, otype)
                ivs.append({"iv": iv, "delta": delta})
        if not ivs:
            return float("nan")
        ivs.sort(key=lambda x: abs(x["delta"] - _ATM_DELTA_TARGET))
        return ivs[0]["iv"]

    def _extract_delta_skew(self, day_df: pl.DataFrame, r: float) -> float:
        candidates = day_df.filter(pl.col("dte") >= 25)
        if len(candidates) == 0:
            return float("nan")
        put_ivs = []
        call_ivs = []
        for row in candidates.iter_rows(named=True):
            mid_price = (row.get("best_bid", 0.0) + row.get("best_ask", 0.0)) / 2.0
            if mid_price <= 0.0:
                continue
            S = row.get("underlying_price", 0.0)
            K = row.get("strike", 0.0)
            T = max(row.get("dte", 0), 1) / 365.0
            otype = row.get("option_type", "call")
            iv = self._iv_solver.solve_iv(S, K, T, r, mid_price, otype)
            if iv is None or math.isnan(iv):
                continue
            delta = self._compute_delta(S, K, T, r, iv, otype)
            if otype == "put" and delta <= _DELTA_PUT_TARGET + 0.05:
                put_ivs.append({"iv": iv, "delta": delta})
            elif otype == "call" and delta >= _DELTA_CALL_TARGET - 0.05:
                call_ivs.append({"iv": iv, "delta": delta})
        if not put_ivs or not call_ivs:
            return float("nan")
        put_ivs.sort(key=lambda x: abs(x["delta"] - _DELTA_PUT_TARGET))
        call_ivs.sort(key=lambda x: abs(x["delta"] - _DELTA_CALL_TARGET))
        return put_ivs[0]["iv"] - call_ivs[0]["iv"]

    @staticmethod
    def _compute_delta(S: float, K: float, T: float, r: float, sigma: float, option_type: str) -> float:
        if T <= 0.0 or sigma <= 0.0:
            return 0.0
        d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        from scipy.stats import norm
        if option_type == "call":
            return float(norm.cdf(d1))
        else:
            return float(norm.cdf(d1) - 1.0)