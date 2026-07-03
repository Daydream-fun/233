from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import structlog

from src.models.enums import Regime
from src.models.hmm_state import ProbMatrix, RegimeOutput

logger = structlog.get_logger(__name__)

_CONFIDENCE_THRESHOLD = 0.75

_INTENT_MAP: Dict[Regime, str] = {
    Regime.PANIC: "在资产价格左侧深水区，构建最大回撤锁定在8%以内、同时最大化吞噬暴涨IV的看跌期权保护组合",
    Regime.BULL_TREND: "在低噪音趋势通道中，构建以卖出虚值Put为主、收取时间衰减权利金的正向收租组合",
    Regime.CHOP: "在高噪音无序震荡区，构建宽行权价跨式/宽跨式组合，最大化收割时间价值",
    Regime.BUBBLE: "在高估值泡沫狂暴区，构建以卖出Call为主、同时买入远期保护Call的倒挂组合",
}

_REGIME_PROB_KEYS: Dict[Regime, str] = {
    Regime.PANIC: "p_panic",
    Regime.BULL_TREND: "p_bull_trend",
    Regime.CHOP: "p_chop",
    Regime.BUBBLE: "p_bubble",
}


class RegimeDecider:
    def __init__(self, confidence_threshold: float = _CONFIDENCE_THRESHOLD):
        self._confidence_threshold = confidence_threshold

    def decide(
        self,
        prob_matrix: ProbMatrix,
        transition_matrix: Optional[Tuple[Tuple[float, ...], ...]] = None,
        log_likelihood: float = 0.0,
        timestamp: float = 0.0,
    ) -> RegimeOutput:
        probs: Dict[Regime, float] = {
            Regime.PANIC: prob_matrix.p_panic,
            Regime.BULL_TREND: prob_matrix.p_bull_trend,
            Regime.CHOP: prob_matrix.p_chop,
            Regime.BUBBLE: prob_matrix.p_bubble,
        }

        dominant_regime = max(probs, key=probs.get)
        confidence = probs[dominant_regime]

        if confidence > self._confidence_threshold:
            intent_description = _INTENT_MAP[dominant_regime]
        else:
            sorted_regimes = sorted(probs.items(), key=lambda x: x[1], reverse=True)
            top_two = sorted_regimes[:2]
            parts: List[str] = []
            for regime, prob in top_two:
                parts.append(
                    f"{regime.value}({prob:.1%}): {_INTENT_MAP[regime]}"
                )
            intent_description = "混合意图 - " + " | ".join(parts)

        if transition_matrix is None:
            transition_matrix = (
                (0.25, 0.25, 0.25, 0.25),
                (0.25, 0.25, 0.25, 0.25),
                (0.25, 0.25, 0.25, 0.25),
                (0.25, 0.25, 0.25, 0.25),
            )

        logger.info(
            "regime_decided",
            dominant_regime=dominant_regime.value,
            confidence=confidence,
            low_confidence=prob_matrix.low_confidence,
            inherited=prob_matrix.inherited,
        )

        return RegimeOutput(
            timestamp=timestamp,
            current_regime=dominant_regime,
            probabilities=prob_matrix,
            transition_matrix=transition_matrix,
            log_likelihood=log_likelihood,
            confidence=confidence,
            intent_description=intent_description,
        )