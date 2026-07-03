import math
import numpy as np
from scipy.stats import norm
from concurrent.futures import ProcessPoolExecutor
from typing import List, Optional, Tuple

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.data_models import IVResult

logger = setup_logger(__name__)

_IV_LOW = 0.001
_IV_HIGH = 5.0
_NR_TOL = 1e-6
_NR_MAX_ITER = 100
_VEGA_FLOOR = 1e-10
_BISECT_TOL = 1e-8
_BISECT_MAX_ITER = 200


def _bs_price_and_vega(S: float, K: float, T: float, r: float, sigma: float, option_type: str) -> Tuple[float, float]:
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


def _solve_iv_single(args: Tuple) -> Optional[float]:
    S, K, T, r, market_price, option_type = args
    if T <= 0.0 or market_price <= 0.0:
        return None

    sigma = 0.5
    for _ in range(_NR_MAX_ITER):
        bs_price, vega = _bs_price_and_vega(S, K, T, r, sigma, option_type)
        diff = bs_price - market_price
        if abs(diff) < _NR_TOL:
            return sigma
        if vega < _VEGA_FLOOR:
            return _bisection_iv(S, K, T, r, market_price, option_type)
        sigma = sigma - diff / vega
        sigma = max(_IV_LOW, min(_IV_HIGH, sigma))
    return _bisection_iv(S, K, T, r, market_price, option_type)


def _bisection_iv(S: float, K: float, T: float, r: float, market_price: float, option_type: str) -> Optional[float]:
    sigma_low = _IV_LOW
    sigma_high = _IV_HIGH
    for _ in range(_BISECT_MAX_ITER):
        sigma_mid = (sigma_low + sigma_high) / 2.0
        bs_price, _ = _bs_price_and_vega(S, K, T, r, sigma_mid, option_type)
        if abs(bs_price - market_price) < _BISECT_TOL:
            return sigma_mid
        if bs_price < market_price:
            sigma_low = sigma_mid
        else:
            sigma_high = sigma_mid
        if (sigma_high - sigma_low) < _BISECT_TOL:
            return sigma_mid
    return (sigma_low + sigma_high) / 2.0


class IVSolver:
    def __init__(self, max_workers: int = 14):
        self._max_workers = max_workers

    @staticmethod
    def solve_iv(S: float, K: float, T: float, r: float, market_price: float, option_type: str = "call") -> Optional[float]:
        result = _solve_iv_single((S, K, T, r, market_price, option_type))
        return result

    def solve_iv_batch(self, ticks: List[Tuple[float, float, float, float, float, str]], max_workers: Optional[int] = None) -> List[Optional[float]]:
        workers = max_workers or self._max_workers
        with ProcessPoolExecutor(max_workers=workers) as executor:
            results = list(executor.map(_solve_iv_single, ticks))
        return results

    @staticmethod
    def solve_iv_with_metadata(S: float, K: float, T: float, r: float, market_price: float, option_type: str = "call", instrument_name: str = "", timestamp: float = 0.0) -> IVResult:
        iv = IVSolver.solve_iv(S, K, T, r, market_price, option_type)
        if iv is None:
            return IVResult(
                instrument_name=instrument_name, timestamp=timestamp,
                iv=float('nan'), delta=float('nan'), dte=max(int(T * 365), 0),
                option_type=option_type, converged=False, method="failed",
            )
        d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * T) / (iv * math.sqrt(T)) if T > 0 and iv > 0 else 0.0
        delta = norm.cdf(d1) if option_type == "call" else norm.cdf(d1) - 1.0
        return IVResult(
            instrument_name=instrument_name, timestamp=timestamp,
            iv=iv, delta=delta, dte=max(int(T * 365), 0),
            option_type=option_type, converged=True, method="newton_raphson",
        )