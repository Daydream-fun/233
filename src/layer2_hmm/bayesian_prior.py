from __future__ import annotations

import numpy as np
import structlog

from src.models.hmm_state import ProbMatrix

logger = structlog.get_logger(__name__)

_ALPHA_MIN = 0.0
_ALPHA_MAX = 0.5
_ALPHA_DEFAULT = 0.2


class BayesianPriorFusion:
    def __init__(self, alpha: float = _ALPHA_DEFAULT):
        self._alpha = float(max(_ALPHA_MIN, min(_ALPHA_MAX, alpha)))

    @property
    def alpha(self) -> float:
        return self._alpha

    @alpha.setter
    def alpha(self, value: float) -> None:
        self._alpha = float(max(_ALPHA_MIN, min(_ALPHA_MAX, value)))

    def _build_prior_adjustment(
        self, nlp_sentiment: float, hawk_dove: float
    ) -> np.ndarray:
        adjustment = np.zeros(4)

        if nlp_sentiment > 0.5 and hawk_dove < -0.3:
            sentiment_strength = min((nlp_sentiment - 0.5) / 0.5, 1.0)
            hawk_strength = min((-0.3 - hawk_dove) / 0.7, 1.0)
            adjustment[1] = sentiment_strength * hawk_strength

        if nlp_sentiment < -0.5 and hawk_dove > 0.3:
            sentiment_strength = min((-0.5 - nlp_sentiment) / 0.5, 1.0)
            hawk_strength = min((hawk_dove - 0.3) / 0.7, 1.0)
            adjustment[0] = sentiment_strength * hawk_strength

        if abs(nlp_sentiment) < 0.2:
            adjustment[2] = 1.0 - abs(nlp_sentiment) / 0.2

        if nlp_sentiment > 0.8 and hawk_dove < -0.5:
            sentiment_strength = min((nlp_sentiment - 0.8) / 0.2, 1.0)
            hawk_strength = min((-0.5 - hawk_dove) / 0.5, 1.0)
            adjustment[3] = sentiment_strength * hawk_strength

        return adjustment

    def fuse(
        self,
        posterior: ProbMatrix,
        nlp_sentiment: float,
        hawk_dove: float,
    ) -> ProbMatrix:
        gamma_posterior = np.array(
            [
                posterior.p_panic,
                posterior.p_bull_trend,
                posterior.p_chop,
                posterior.p_bubble,
            ]
        )

        prior_adjustment = self._build_prior_adjustment(nlp_sentiment, hawk_dove)

        gamma_adjusted = gamma_posterior * (1.0 + self._alpha * prior_adjustment)

        gamma_adjusted = np.maximum(gamma_adjusted, 0.0)

        total = gamma_adjusted.sum()
        if total < 1e-10:
            logger.warn("bayesian_fusion_zero_total_returning_uniform")
            return ProbMatrix(
                low_confidence=posterior.low_confidence,
                inherited=posterior.inherited,
            )

        gamma_final = gamma_adjusted / total

        logger.info(
            "bayesian_fusion_complete",
            alpha=self._alpha,
            prior_adjustment=prior_adjustment.tolist(),
            posterior=gamma_posterior.tolist(),
            final=gamma_final.tolist(),
        )

        return ProbMatrix(
            p_panic=float(gamma_final[0]),
            p_bull_trend=float(gamma_final[1]),
            p_chop=float(gamma_final[2]),
            p_bubble=float(gamma_final[3]),
            low_confidence=posterior.low_confidence,
            inherited=posterior.inherited,
        )