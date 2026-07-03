import math

import structlog

from src.models.market_data import OptionChainData, OptionQuote

logger = structlog.get_logger(__name__)

_SKEW_WIDTH_BASE_MULTIPLIER = 1.0
_SKEW_MAX_MULTIPLIER = 3.0
_SKEW_THRESHOLD = 0.05


class SkewAdaptiveEngine:

    def __init__(
        self,
        skew_threshold: float = _SKEW_THRESHOLD,
        max_multiplier: float = _SKEW_MAX_MULTIPLIER,
        base_multiplier: float = _SKEW_WIDTH_BASE_MULTIPLIER,
    ):
        self._skew_threshold = skew_threshold
        self._max_multiplier = max_multiplier
        self._base_multiplier = base_multiplier

    @staticmethod
    def compute_skew(chain: OptionChainData, near_strike_pct: float = 0.95, far_strike_pct: float = 0.85) -> float:
        spot = chain.spot_price
        near_strike = spot * near_strike_pct
        far_strike = spot * far_strike_pct
        near_iv = 0.0
        far_iv = 0.0
        near_found = False
        far_found = False
        for q in chain.quotes:
            if q.option_type != "put":
                continue
            if abs(q.strike - near_strike) / spot < 0.02:
                near_iv = q.implied_vol
                near_found = True
            if abs(q.strike - far_strike) / spot < 0.02:
                far_iv = q.implied_vol
                far_found = True
        if not near_found or not far_found:
            best_near = None
            best_far = None
            for q in chain.quotes:
                if q.option_type != "put":
                    continue
                if best_near is None or abs(q.strike - near_strike) < abs(best_near.strike - near_strike):
                    best_near = q
                if best_far is None or abs(q.strike - far_strike) < abs(best_far.strike - far_strike):
                    best_far = q
            near_iv = best_near.implied_vol if best_near else 0.0
            far_iv = best_far.implied_vol if best_far else 0.0
        skew = far_iv - near_iv
        logger.info("skew_computed", skew=skew, near_iv=near_iv, far_iv=far_iv, near_strike=near_strike, far_strike=far_strike)
        return skew

    def compute_width_multiplier(self, skew: float) -> float:
        if abs(skew) <= self._skew_threshold:
            return self._base_multiplier
        excess = abs(skew) - self._skew_threshold
        multiplier = self._base_multiplier + excess * 10.0
        multiplier = min(multiplier, self._max_multiplier)
        multiplier = max(multiplier, self._base_multiplier)
        logger.info("width_multiplier_computed", skew=skew, multiplier=multiplier)
        return multiplier

    def adapt_spread_width(self, base_width: float, skew: float) -> float:
        multiplier = self.compute_width_multiplier(skew)
        adapted = base_width * multiplier
        logger.info("spread_width_adapted", base_width=base_width, skew=skew, multiplier=multiplier, adapted_width=adapted)
        return adapted