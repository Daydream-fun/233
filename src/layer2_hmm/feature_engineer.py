from __future__ import annotations

import numpy as np
import pandas as pd
import structlog

from src.models.enums import DataQuality
from src.models.hmm_state import FeatureVector

logger = structlog.get_logger(__name__)


class FeatureEngineer:
    def __init__(
        self,
        kama_period: int = 10,
        kama_fast_period: int = 2,
        kama_slow_period: int = 30,
        mvrv_window: int = 365,
    ):
        self._kama_period = kama_period
        self._kama_fast_period = kama_fast_period
        self._kama_slow_period = kama_slow_period
        self._mvrv_window = mvrv_window

    def compute_kama(
        self,
        price_series: np.ndarray,
        period: int = 10,
        fast_sc: float | None = None,
        slow_sc: float | None = None,
    ) -> np.ndarray:
        if fast_sc is None:
            fast_sc = 2.0 / (self._kama_fast_period + 1)
        if slow_sc is None:
            slow_sc = 2.0 / (self._kama_slow_period + 1)
        n = len(price_series)
        kama = np.full(n, np.nan)
        if n < period + 1:
            return kama
        clean = price_series.copy()
        for i in range(1, n):
            if np.isnan(clean[i]):
                clean[i] = clean[i - 1] if not np.isnan(clean[i - 1]) else 0.0
        kama[period] = clean[period]
        for t in range(period + 1, n):
            direction = abs(clean[t] - clean[t - period])
            volatility = np.sum(np.abs(np.diff(clean[t - period : t + 1])))
            if volatility < 1e-10:
                er = 0.0
            else:
                er = direction / volatility
            sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2
            kama[t] = kama[t - 1] + sc * (clean[t] - kama[t - 1])
        return kama

    @staticmethod
    def compute_mvrv_zscore(
        market_cap: np.ndarray,
        realized_cap: np.ndarray,
        window: int = 365,
    ) -> np.ndarray:
        safe_realized = np.where(realized_cap < 1e-10, 1e-10, realized_cap)
        mvrv_ratio = market_cap / safe_realized
        mvrv_ratio = np.where(np.isnan(mvrv_ratio), 1.0, mvrv_ratio)
        mvrv_ratio = np.where(np.isinf(mvrv_ratio), 1.0, mvrv_ratio)
        s = pd.Series(mvrv_ratio)
        rolling_mean = s.rolling(window=window, min_periods=1).mean().values
        rolling_std = s.rolling(window=window, min_periods=1).std().values
        rolling_std = np.where(np.isnan(rolling_std), 1e-10, rolling_std)
        rolling_std = np.where(rolling_std < 1e-10, 1e-10, rolling_std)
        z_score = (mvrv_ratio - rolling_mean) / rolling_std
        z_score = np.where(np.isnan(z_score), 0.0, z_score)
        z_score = np.where(np.isinf(z_score), 0.0, z_score)
        return z_score

    @staticmethod
    def compute_treasury_yield_velocity(
        yield_series: np.ndarray, n: int = 1
    ) -> np.ndarray:
        length = len(yield_series)
        if length == 0:
            return np.array([])
        if length <= n:
            return np.zeros(length)
        velocity = np.zeros(length)
        velocity[n:] = (yield_series[n:] - yield_series[:-n]) / n
        velocity = np.where(np.isnan(velocity), 0.0, velocity)
        velocity = np.where(np.isinf(velocity), 0.0, velocity)
        return velocity

    @staticmethod
    def compute_stablecoin_flow_velocity(
        supply_series: np.ndarray, n: int = 1
    ) -> np.ndarray:
        length = len(supply_series)
        if length == 0:
            return np.array([])
        if length <= n:
            return np.zeros(length)
        velocity = np.zeros(length)
        safe_denom = np.where(supply_series[:-n] < 1e-10, 1e-10, supply_series[:-n])
        velocity[n:] = (supply_series[n:] - supply_series[:-n]) / safe_denom / n
        velocity = np.where(np.isnan(velocity), 0.0, velocity)
        velocity = np.where(np.isinf(velocity), 0.0, velocity)
        return velocity

    def build_feature_vector(
        self,
        market_cap: np.ndarray,
        realized_cap: np.ndarray,
        treasury_yield: np.ndarray,
        stablecoin_supply: np.ndarray,
        nlp_sentiment_score: float,
        data_qualities: list[DataQuality] | None = None,
    ) -> FeatureVector:
        mvrv_zscore_arr = self.compute_mvrv_zscore(
            market_cap, realized_cap, self._mvrv_window
        )
        kama_fast_sc = 2.0 / (self._kama_fast_period + 1)
        kama_slow_sc = 2.0 / (self._kama_slow_period + 1)
        mvrv_kama = self.compute_kama(
            mvrv_zscore_arr, self._kama_period, kama_fast_sc, kama_slow_sc
        )
        mvrv_zscore = 0.0
        for idx in range(len(mvrv_kama) - 1, -1, -1):
            if not np.isnan(mvrv_kama[idx]):
                mvrv_zscore = float(mvrv_kama[idx])
                break

        yield_vel_arr = self.compute_treasury_yield_velocity(treasury_yield, n=1)
        yield_vel = float(yield_vel_arr[-1]) if len(yield_vel_arr) > 0 else 0.0

        stablecoin_vel_arr = self.compute_stablecoin_flow_velocity(
            stablecoin_supply, n=1
        )
        stablecoin_vel = float(stablecoin_vel_arr[-1]) if len(stablecoin_vel_arr) > 0 else 0.0

        if data_qualities is not None:
            expired_count = sum(
                1 for dq in data_qualities if dq == DataQuality.EXPIRED
            )
            if expired_count > 0:
                logger.warn(
                    "feature_vector_expired_inputs", expired_count=expired_count
                )

        return FeatureVector(
            mvrv_zscore=mvrv_zscore,
            treasury_yield_velocity=yield_vel,
            stablecoin_flow_velocity=stablecoin_vel,
            nlp_sentiment_score=nlp_sentiment_score,
        )