import math
import os
import multiprocessing
from collections import defaultdict
from datetime import datetime
from typing import List, Optional, Dict, Tuple, Any

import polars as pl
from scipy.stats import norm
from scipy.interpolate import CubicSpline
import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.degradation_store import DegradationEventStore
from src.ml_training.models.data_models import IVResult
from src.ml_training.models.rolling_etl_models import (
    MonthlyFeatureMatrix,
    DegradationEvent,
    DegradationReason,
    RollingETLConfig,
)
from src.ml_training.iv_floor_enforcer import IVFloorEnforcer

logger = setup_logger(__name__)

_IV_LOW = 0.001
_IV_HIGH = 5.0
_NR_TOL = 1e-6
_NR_MAX_ITER = 100
_VEGA_FLOOR = 1e-10
_BISECT_TOL = 1e-8
_BISECT_MAX_ITER = 200
_ATM_DTE_TOLERANCE = 5
_ATM_DELTA_TARGET = 0.50
_ATM_DELTA_TOLERANCE = 0.05
_SKEW_DELTA_TARGET = 0.25
_MAX_MEMORY_GB = 16.0


def _bs_price_and_vega(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str
) -> Tuple[float, float]:
    if T <= 0.0:
        intrinsic = max(S - K, 0.0) if option_type == "call" else max(K - S, 0.0)
        return intrinsic, 0.0
    sqrt_T = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_T)
    d2 = d1 - sigma * sqrt_T
    if option_type == "call":
        price = S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
    else:
        price = K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
    vega = S * sqrt_T * norm.pdf(d1)
    return price, vega


def _bisection_iv(
    S: float, K: float, T: float, r: float, market_price: float, option_type: str
) -> float:
    sigma_low = _IV_LOW
    sigma_high = _IV_HIGH
    for _ in range(_BISECT_MAX_ITER):
        sigma_mid = (sigma_low + sigma_high) / 2.0
        try:
            bs_price, _ = _bs_price_and_vega(S, K, T, r, sigma_mid, option_type)
        except Exception:
            return float("nan")
        if abs(bs_price - market_price) < _BISECT_TOL:
            return sigma_mid
        if bs_price < market_price:
            sigma_low = sigma_mid
        else:
            sigma_high = sigma_mid
        if (sigma_high - sigma_low) < _BISECT_TOL:
            return sigma_mid
    return float("nan")


def solve_implied_volatility(
    S: float,
    K: float,
    T: float,
    r: float,
    market_price: float,
    option_type: str,
    sigma_init: float = 0.5,
) -> float:
    if S <= 0 or K <= 0 or T <= 0 or market_price <= 0:
        return float("nan")
    if option_type not in ("call", "put"):
        return float("nan")

    sigma = sigma_init
    for i in range(_NR_MAX_ITER):
        try:
            bs_price, vega = _bs_price_and_vega(S, K, T, r, sigma, option_type)
        except Exception:
            return float("nan")

        diff = bs_price - market_price
        if abs(diff) < _NR_TOL:
            return max(_IV_LOW, min(sigma, _IV_HIGH))

        if vega < _VEGA_FLOOR:
            result = _bisection_iv(S, K, T, r, market_price, option_type)
            return max(_IV_LOW, min(result, _IV_HIGH))

        sigma = sigma - diff / vega
        sigma = max(_IV_LOW, min(sigma, _IV_HIGH))

    result = _bisection_iv(S, K, T, r, market_price, option_type)
    return max(_IV_LOW, min(result, _IV_HIGH))


def _compute_delta(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str
) -> float:
    if T <= 0.0 or sigma <= 0.0:
        return 0.0
    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
    if option_type == "call":
        return float(norm.cdf(d1))
    else:
        return float(norm.cdf(d1) - 1.0)


def _solve_daily_iv(
    date: str, ticks: List[Dict[str, Any]], risk_free_rate: float
) -> List[IVResult]:
    results = []
    for tick in ticks:
        S = tick.get("underlying_price", 0.0)
        K = tick.get("strike", 0.0)
        dte = tick.get("dte", 0)
        T = dte / 365.25
        option_type = tick.get("option_type", "call")
        best_bid = tick.get("best_bid", 0.0)
        best_ask = tick.get("best_ask", 0.0)

        if best_bid <= 0 or best_ask <= 0:
            results.append(
                IVResult(
                    instrument_name=tick.get("instrument_name", ""),
                    timestamp=tick.get("timestamp", 0.0),
                    iv=float("nan"),
                    delta=float("nan"),
                    dte=dte,
                    option_type=option_type,
                    converged=False,
                    method="failed",
                )
            )
            continue

        market_price = (best_bid + best_ask) / 2.0
        iv = solve_implied_volatility(S, K, T, risk_free_rate, market_price, option_type)

        if iv == iv:
            delta = _compute_delta(S, K, T, risk_free_rate, iv, option_type)
            results.append(
                IVResult(
                    instrument_name=tick.get("instrument_name", ""),
                    timestamp=tick.get("timestamp", 0.0),
                    iv=iv,
                    delta=delta,
                    dte=dte,
                    option_type=option_type,
                    converged=True,
                    method="newton_raphson",
                )
            )
        else:
            results.append(
                IVResult(
                    instrument_name=tick.get("instrument_name", ""),
                    timestamp=tick.get("timestamp", 0.0),
                    iv=float("nan"),
                    delta=float("nan"),
                    dte=dte,
                    option_type=option_type,
                    converged=False,
                    method="failed",
                )
            )
    return results


class LazyFrameLoader:
    @staticmethod
    def load_and_filter(local_path: str, min_dte: int = 1) -> pl.DataFrame:
        lf = pl.scan_csv(
            local_path,
            infer_schema_length=10000,
            null_values=["", "null", "NaN"],
            ignore_errors=True,
        )

        lf = lf.with_columns(
            (
                (pl.col("expiry_ts") - pl.col("timestamp")) / 86400.0
            )
            .cast(pl.Int32)
            .alias("dte")
        )

        lf = lf.filter(
            (pl.col("dte") >= min_dte)
            & (pl.col("best_bid").is_not_null())
            & (pl.col("best_ask").is_not_null())
            & (pl.col("best_bid") > 0)
            & (pl.col("best_ask") > 0)
        )

        df = lf.collect()

        mem_mb = df.estimated_size() / (1024 ** 2)
        if mem_mb > _MAX_MEMORY_GB * 1024:
            raise MemoryError(
                f"单月数据内存占用 {mem_mb:.0f}MB 超过 {_MAX_MEMORY_GB}GB 限制"
            )

        logger.info(
            "lazyframe_load_complete",
            rows=df.height,
            cols=df.width,
            mem_mb=round(mem_mb, 2),
        )
        return df


class FeatureExtractor:
    @staticmethod
    def extract_30d_atm_iv(
        iv_results: List[IVResult], target_dte: int = 30
    ) -> Dict[str, float]:
        daily_groups: Dict[str, List[IVResult]] = defaultdict(list)
        for r in iv_results:
            ts = r.timestamp
            date_str = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
            daily_groups[date_str].append(r)

        daily_atm_iv: Dict[str, float] = {}
        for date, ticks in sorted(daily_groups.items()):
            candidates = [
                t
                for t in ticks
                if abs(t.dte - target_dte) <= _ATM_DTE_TOLERANCE
                and t.iv == t.iv
            ]
            if not candidates:
                daily_atm_iv[date] = float("nan")
                continue

            best = min(candidates, key=lambda t: abs(abs(t.delta) - _ATM_DELTA_TARGET))
            if abs(abs(best.delta) - _ATM_DELTA_TARGET) > _ATM_DELTA_TOLERANCE:
                daily_atm_iv[date] = float("nan")
                continue

            daily_atm_iv[date] = best.iv
        return daily_atm_iv

    @staticmethod
    def extract_25_delta_skew(
        iv_results: List[IVResult], target_dte: int = 30
    ) -> Dict[str, float]:
        daily_groups: Dict[str, List[IVResult]] = defaultdict(list)
        for r in iv_results:
            ts = r.timestamp
            date_str = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
            daily_groups[date_str].append(r)

        daily_skew: Dict[str, float] = {}
        for date, ticks in sorted(daily_groups.items()):
            candidates = [
                t
                for t in ticks
                if abs(t.dte - target_dte) <= _ATM_DTE_TOLERANCE
                and t.iv == t.iv
            ]
            if not candidates:
                daily_skew[date] = float("nan")
                continue

            put_candidates = [t for t in candidates if t.option_type == "put"]
            call_candidates = [t for t in candidates if t.option_type == "call"]

            put_25 = min(
                put_candidates,
                key=lambda t: abs(t.delta - (-_SKEW_DELTA_TARGET)),
                default=None,
            )
            call_25 = min(
                call_candidates,
                key=lambda t: abs(t.delta - _SKEW_DELTA_TARGET),
                default=None,
            )

            if put_25 is None or call_25 is None:
                daily_skew[date] = float("nan")
                continue

            daily_skew[date] = put_25.iv - call_25.iv
        return daily_skew


class InterpolationTolerance:
    def __init__(
        self,
        degradation_store: Optional[DegradationEventStore] = None,
        max_ffill_gap: int = 5,
        spline_boundary: int = 10,
    ):
        self._degradation_store = degradation_store
        self._max_ffill_gap = max_ffill_gap
        self._spline_boundary = spline_boundary

    def apply(self, daily_values: Dict[str, float]) -> Dict[str, float]:
        if not daily_values:
            return daily_values

        dates_sorted = sorted(daily_values.keys())
        values = [daily_values[d] for d in dates_sorted]
        interpolated_flags = [False] * len(values)

        gap_segments = self._identify_gaps(values)

        for gap_start, gap_end in gap_segments:
            gap_length = gap_end - gap_start + 1

            if gap_length <= self._max_ffill_gap:
                fill_value = None
                for j in range(gap_start - 1, -1, -1):
                    if values[j] == values[j]:
                        fill_value = values[j]
                        break
                if fill_value is not None:
                    for j in range(gap_start, gap_end + 1):
                        values[j] = fill_value
                        interpolated_flags[j] = True
            else:
                spline_result = self._apply_spline(values, gap_start, gap_end)
                if spline_result is not None:
                    for j in range(gap_start, gap_end + 1):
                        idx = j - gap_start
                        val = spline_result[idx]
                        if val != val:
                            continue
                        clipped = max(-5.0, min(val, 5.0))
                        if clipped != val:
                            logger.warn(
                                "spline_clamped",
                                date=dates_sorted[j],
                                original=round(val, 4),
                                clipped=round(clipped, 4),
                            )
                        values[j] = clipped
                        interpolated_flags[j] = True

        result = {}
        for i, d in enumerate(dates_sorted):
            result[d] = values[i]

        return result

    def apply_with_flags(
        self, daily_values: Dict[str, float]
    ) -> Tuple[Dict[str, float], Dict[str, bool]]:
        if not daily_values:
            return daily_values, {}

        dates_sorted = sorted(daily_values.keys())
        values = [daily_values[d] for d in dates_sorted]
        interpolated_flags = [False] * len(values)

        gap_segments = self._identify_gaps(values)

        for gap_start, gap_end in gap_segments:
            gap_length = gap_end - gap_start + 1

            if gap_length <= self._max_ffill_gap:
                fill_value = None
                for j in range(gap_start - 1, -1, -1):
                    if values[j] == values[j]:
                        fill_value = values[j]
                        break
                if fill_value is not None:
                    for j in range(gap_start, gap_end + 1):
                        values[j] = fill_value
                        interpolated_flags[j] = True
            else:
                spline_result = self._apply_spline(values, gap_start, gap_end)
                if spline_result is not None:
                    for j in range(gap_start, gap_end + 1):
                        idx = j - gap_start
                        val = spline_result[idx]
                        if val != val:
                            continue
                        clipped = max(-5.0, min(val, 5.0))
                        values[j] = clipped
                        interpolated_flags[j] = True

        value_result = {}
        flag_result = {}
        for i, d in enumerate(dates_sorted):
            value_result[d] = values[i]
            flag_result[d] = interpolated_flags[i]

        return value_result, flag_result

    def _identify_gaps(self, values: List[float]) -> List[Tuple[int, int]]:
        gap_segments = []
        current_gap_start = None
        for i, v in enumerate(values):
            if v != v:
                if current_gap_start is None:
                    current_gap_start = i
            else:
                if current_gap_start is not None:
                    gap_segments.append((current_gap_start, i - 1))
                    current_gap_start = None
        if current_gap_start is not None:
            gap_segments.append((current_gap_start, len(values) - 1))
        return gap_segments

    def _apply_spline(
        self, values: List[float], gap_start: int, gap_end: int
    ) -> Optional[List[float]]:
        pre_points = []
        for j in range(gap_start - 1, max(-1, gap_start - self._spline_boundary - 1), -1):
            if values[j] == values[j]:
                pre_points.append((j, values[j]))
        pre_points.reverse()

        post_points = []
        for j in range(gap_end + 1, min(len(values), gap_end + self._spline_boundary + 1)):
            if values[j] == values[j]:
                post_points.append((j, values[j]))

        if len(pre_points) < 1 or len(post_points) < 1:
            logger.warn(
                "spline_boundary_insufficient",
                pre=len(pre_points),
                post=len(post_points),
            )
            return None

        anchor_x = [p[0] for p in pre_points] + [p[0] for p in post_points]
        anchor_y = [p[1] for p in pre_points] + [p[1] for p in post_points]

        try:
            cs = CubicSpline(anchor_x, anchor_y, extrapolate=False)
            gap_indices = list(range(gap_start, gap_end + 1))
            interpolated = cs(gap_indices)
            result = []
            for val in interpolated:
                if val != val:
                    result.append(float("nan"))
                else:
                    result.append(float(val))
            return result
        except Exception as e:
            logger.error("spline_interpolation_failed", error=str(e))
            return None


class MultiCoreProcessor:
    def __init__(self, config: Optional[RollingETLConfig] = None,
                 iv_floor_enforcer: Optional[IVFloorEnforcer] = None):
        self._config = config or RollingETLConfig()
        self._n_workers = self._config.n_workers or os.cpu_count() or 1
        self._iv_floor_enforcer = iv_floor_enforcer or IVFloorEnforcer(
            iv_floor_low=self._config.iv_floor_low,
            iv_floor_high=self._config.iv_floor_high,
        )

    def process_monthly_data(
        self, month: str, local_path: str
    ) -> MonthlyFeatureMatrix:
        df = LazyFrameLoader.load_and_filter(local_path)

        iv_results = self._batch_solve_iv(df)

        iv_results = self._iv_floor_enforcer.enforce(iv_results)

        daily_atm_iv = FeatureExtractor.extract_30d_atm_iv(iv_results)
        daily_skew = FeatureExtractor.extract_25_delta_skew(iv_results)

        interp = InterpolationTolerance(
            max_ffill_gap=self._config.max_ffill_gap,
            spline_boundary=self._config.spline_boundary,
        )
        daily_atm_iv = interp.apply(daily_atm_iv)
        daily_skew, skew_flags = interp.apply_with_flags(daily_skew)

        all_dates = sorted(set(daily_atm_iv.keys()) | set(daily_skew.keys()))

        dates = []
        atm_ivs = []
        skews = []
        skew_interp = []
        for d in all_dates:
            dates.append(d)
            atm_ivs.append(daily_atm_iv.get(d, float("nan")))
            skews.append(daily_skew.get(d, float("nan")))
            skew_interp.append(skew_flags.get(d, False))

        logger.info(
            "monthly_process_complete",
            month=month,
            days=len(dates),
            iv_results=len(iv_results),
        )

        return MonthlyFeatureMatrix(
            month=month,
            dates=tuple(dates),
            thirty_d_atm_iv=tuple(atm_ivs),
            twenty_five_delta_skew=tuple(skews),
            twenty_five_delta_skew_interpolated=tuple(skew_interp),
        )

    def _batch_solve_iv(self, df: pl.DataFrame) -> List[IVResult]:
        records = df.to_dicts()

        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for rec in records:
            ts = rec.get("timestamp", 0.0)
            try:
                date_key = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
            except (OSError, ValueError):
                date_key = "unknown"
            grouped[date_key].append(rec)

        tasks = list(grouped.items())

        with multiprocessing.Pool(processes=self._n_workers) as pool:
            results = pool.starmap(
                _solve_daily_iv,
                [(date, ticks, self._config.risk_free_rate) for date, ticks in tasks],
            )

        iv_results = []
        for daily_result in results:
            iv_results.extend(daily_result)

        return iv_results