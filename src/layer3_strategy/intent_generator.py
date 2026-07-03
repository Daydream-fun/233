from dataclasses import dataclass

import structlog

from src.models.enums import Regime
from src.models.hmm_state import ProbMatrix

logger = structlog.get_logger(__name__)

_PANIC_THRESHOLD = 0.75

_INTENT_TABLE = {
    Regime.PANIC: {
        "intent": "protective_put_combo",
        "description": "看跌保护组合",
        "target_delta_range": (0.05, 0.10),
        "direction": "defensive",
    },
    Regime.BULL_TREND: {
        "intent": "short_put_income",
        "description": "正向收租组合",
        "target_delta_range": (0.15, 0.25),
        "direction": "offensive",
    },
    Regime.CHOP: {
        "intent": "strangle_neutral",
        "description": "宽跨式组合",
        "target_delta_range": (-0.05, 0.05),
        "direction": "neutral",
    },
    Regime.BUBBLE: {
        "intent": "inverted_call_spread",
        "description": "倒挂组合",
        "target_delta_range": (0.05, 0.15),
        "direction": "defensive_offensive",
    },
}


@dataclass(frozen=True)
class StrategyIntent:
    regime: Regime
    intent_name: str
    description: str
    target_delta_range: tuple
    direction: str
    panic_zone: bool
    confidence: float


class IntentGenerator:

    def __init__(self, panic_threshold: float = _PANIC_THRESHOLD):
        self._panic_threshold = panic_threshold

    def generate(self, probabilities: ProbMatrix) -> StrategyIntent:
        prob_map = {
            Regime.PANIC: probabilities.p_panic,
            Regime.BULL_TREND: probabilities.p_bull_trend,
            Regime.CHOP: probabilities.p_chop,
            Regime.BUBBLE: probabilities.p_bubble,
        }
        dominant_regime = max(prob_map, key=prob_map.get)
        dominant_prob = prob_map[dominant_regime]
        panic_zone = probabilities.p_panic > self._panic_threshold
        if panic_zone:
            dominant_regime = Regime.PANIC
            dominant_prob = probabilities.p_panic
            logger.warning("panic_zone_activated", p_panic=probabilities.p_panic)
        intent_cfg = _INTENT_TABLE[dominant_regime]
        intent = StrategyIntent(
            regime=dominant_regime,
            intent_name=intent_cfg["intent"],
            description=intent_cfg["description"],
            target_delta_range=intent_cfg["target_delta_range"],
            direction=intent_cfg["direction"],
            panic_zone=panic_zone,
            confidence=float(dominant_prob),
        )
        logger.info(
            "intent_generated",
            regime=dominant_regime.value,
            intent=intent.intent_name,
            panic_zone=panic_zone,
            confidence=intent.confidence,
        )
        return intent
