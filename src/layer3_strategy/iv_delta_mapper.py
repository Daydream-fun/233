import math

import numpy as np
import structlog

from src.models.hmm_state import ProbMatrix
from src.models.enums import Regime

logger = structlog.get_logger(__name__)

_DELTA_ABS_MAX = 0.30
_IVR_EXTREME_THRESHOLD = 0.80
_DVOL_DERIV_THRESHOLD = 0.0
_EXTREME_SAFETY_DELTA = (0.05, 0.10)


class IVDeltaMapper:

    def __init__(
        self,
        delta_abs_max: float = _DELTA_ABS_MAX,
        ivr_extreme_threshold: float = _IVR_EXTREME_THRESHOLD,
        dvol_deriv_threshold: float = _DVOL_DERIV_THRESHOLD,
    ):
        self._delta_abs_max = delta_abs_max
        self._ivr_extreme_threshold = ivr_extreme_threshold
        self._dvol_deriv_threshold = dvol_deriv_threshold

    @staticmethod
    def compute_ivr(current_dvol: float, historical_dvols) -> float:
        arr = np.asarray(historical_dvols, dtype=np.float64)
        if arr.size == 0:
            return 0.5
        rank = float(np.sum(arr < current_dvol))
        ivr = rank / arr.size
        return float(np.clip(ivr, 0.0, 1.0))

    @staticmethod
    def compute_dvol_derivative(dvol_series: list) -> float:
        if len(dvol_series) < 2:
            return 0.0
        arr = np.array(dvol_series, dtype=np.float64)
        derivative = float(arr[-1] - arr[-2])
        return derivative

    def map_delta_range(
        self,
        ivr: float,
        dvol_derivative: float,
        base_delta_range: tuple,
        regime: Regime,
    ) -> tuple:
        lo, hi = base_delta_range
        if ivr > self._ivr_extreme_threshold and dvol_derivative <= self._dvol_deriv_threshold:
            lo, hi = _EXTREME_SAFETY_DELTA
            logger.warning(
                "extreme_safety_delta_activated",
                ivr=ivr,
                dvol_derivative=dvol_derivative,
                delta_range=(lo, hi),
            )
        lo = max(-self._delta_abs_max, min(self._delta_abs_max, lo))
        hi = max(-self._delta_abs_max, min(self._delta_abs_max, hi))
        if abs(lo) > self._delta_abs_max:
            lo = math.copysign(self._delta_abs_max, lo)
        if abs(hi) > self._delta_abs_max:
            hi = math.copysign(self._delta_abs_max, hi)
        if lo > hi:
            lo, hi = hi, lo
        logger.info(
            "delta_range_mapped",
            ivr=ivr,
            dvol_derivative=dvol_derivative,
            regime=regime.value,
            delta_range=(lo, hi),
        )
        return (lo, hi)