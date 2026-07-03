from __future__ import annotations

import time
from typing import List, Optional, Tuple

import numpy as np
import structlog
from hmmlearn.hmm import GaussianHMM

from src.models.enums import DataQuality, Regime
from src.models.hmm_state import FeatureVector, ProbMatrix

logger = structlog.get_logger(__name__)

_REGIME_INDEX = {
    0: Regime.PANIC,
    1: Regime.BULL_TREND,
    2: Regime.CHOP,
    3: Regime.BUBBLE,
}
_INFERENCE_TIMEOUT_SECONDS = 30.0
_INFERENCE_INTERVAL_SECONDS = 4.0 * 3600.0
_N_COMPONENTS = 4
_CONVERGENCE_THRESHOLD = 1e-6
_MAX_ITERATIONS = 500


class HMMEngine:
    def __init__(
        self,
        n_components: int = _N_COMPONENTS,
        convergence_threshold: float = _CONVERGENCE_THRESHOLD,
        max_iterations: int = _MAX_ITERATIONS,
        inference_interval_seconds: float = _INFERENCE_INTERVAL_SECONDS,
    ):
        self._n_components = n_components
        self._convergence_threshold = convergence_threshold
        self._max_iterations = max_iterations
        self._inference_interval_seconds = inference_interval_seconds
        self._model: Optional[GaussianHMM] = None
        self._last_prob_matrix: Optional[ProbMatrix] = None
        self._last_transition_matrix: Optional[np.ndarray] = None
        self._last_inference_time: float = 0.0
        self._feature_means: Optional[np.ndarray] = None
        self._trained: bool = False

    def train(self, observations: np.ndarray) -> bool:
        if len(observations) < 365:
            logger.warn(
                "hmm_training_insufficient_data", data_length=len(observations)
            )

        self._feature_means = np.nanmean(observations, axis=0)
        if np.any(np.isnan(self._feature_means)):
            self._feature_means = np.nan_to_num(self._feature_means, nan=0.0)

        observations_clean = observations.copy()
        for col in range(observations_clean.shape[1]):
            mask = np.isnan(observations_clean[:, col])
            observations_clean[mask, col] = self._feature_means[col]

        self._model = GaussianHMM(
            n_components=self._n_components,
            covariance_type="full",
            n_iter=self._max_iterations,
            tol=self._convergence_threshold,
            random_state=42,
        )

        try:
            self._model.fit(observations_clean)
            converged = self._model.monitor_.converged
            self._trained = True

            if not converged:
                logger.warn(
                    "hmm_training_not_converged",
                    iterations=self._model.monitor_.iter,
                )
                if self._last_prob_matrix is not None:
                    logger.warn("hmm_using_last_valid_matrix_inherited")
                return False

            logger.info(
                "hmm_training_complete",
                n_components=self._n_components,
                converged=converged,
            )
            return True

        except Exception as e:
            logger.error("hmm_training_failed", error=str(e))
            if self._last_prob_matrix is not None:
                logger.warn("hmm_training_failed_using_last_valid_inherited")
            return False

    def should_infer(self) -> bool:
        return (time.time() - self._last_inference_time) >= self._inference_interval_seconds

    def infer(
        self,
        feature_vector: FeatureVector,
        data_qualities: Optional[List[DataQuality]] = None,
    ) -> Tuple[ProbMatrix, Tuple[Tuple[float, ...], ...]]:
        if not self._trained or self._model is None:
            logger.warn("hmm_not_trained_returning_uniform")
            return ProbMatrix(), self._make_uniform_transition()

        low_confidence = False
        expired_count = 0
        if data_qualities is not None:
            expired_count = sum(
                1 for dq in data_qualities if dq == DataQuality.EXPIRED
            )
            if expired_count > 0:
                low_confidence = True
                logger.warn(
                    "hmm_infer_expired_inputs", expired_count=expired_count
                )

        observation = np.array(
            [[
                feature_vector.mvrv_zscore,
                feature_vector.treasury_yield_velocity,
                feature_vector.stablecoin_flow_velocity,
                feature_vector.nlp_sentiment_score,
            ]]
        )

        if self._feature_means is not None:
            for i in range(observation.shape[1]):
                if np.isnan(observation[0, i]):
                    observation[0, i] = self._feature_means[i]

        try:
            start_time = time.time()
            posterior_probs = self._model.predict_proba(observation)
            elapsed = time.time() - start_time

            if elapsed > _INFERENCE_TIMEOUT_SECONDS:
                logger.warn("hmm_inference_slow", elapsed=elapsed)

            probs = posterior_probs[0].copy()

            if low_confidence and expired_count > 0:
                uniform = np.ones(self._n_components) / self._n_components
                blend_factor = min(expired_count / 4.0, 0.5)
                probs = probs * (1.0 - blend_factor) + uniform * blend_factor

            total = probs.sum()
            if total < 1e-10:
                probs = np.ones(self._n_components) / self._n_components
            else:
                probs = probs / total

            prob_matrix = ProbMatrix(
                p_panic=float(probs[0]),
                p_bull_trend=float(probs[1]),
                p_chop=float(probs[2]),
                p_bubble=float(probs[3]),
                low_confidence=low_confidence,
            )

            self._last_prob_matrix = prob_matrix
            self._last_inference_time = time.time()

            transition_tuple = self._transmat_to_tuple(self._model.transmat_)
            self._last_transition_matrix = self._model.transmat_.copy()

            return prob_matrix, transition_tuple

        except Exception as e:
            logger.error("hmm_inference_failed", error=str(e))
            if self._last_prob_matrix is not None:
                logger.warn("hmm_inference_failed_using_last_valid_inherited")
                inherited = ProbMatrix(
                    p_panic=self._last_prob_matrix.p_panic,
                    p_bull_trend=self._last_prob_matrix.p_bull_trend,
                    p_chop=self._last_prob_matrix.p_chop,
                    p_bubble=self._last_prob_matrix.p_bubble,
                    low_confidence=low_confidence,
                    inherited=True,
                )
                trans = (
                    self._transmat_to_tuple(self._last_transition_matrix)
                    if self._last_transition_matrix is not None
                    else self._make_uniform_transition()
                )
                return inherited, trans

            return (
                ProbMatrix(low_confidence=True),
                self._make_uniform_transition(),
            )

    def _transmat_to_tuple(
        self, transmat: np.ndarray
    ) -> Tuple[Tuple[float, ...], ...]:
        return tuple(tuple(float(v) for v in row) for row in transmat)

    def _make_uniform_transition(self) -> Tuple[Tuple[float, ...], ...]:
        val = 1.0 / self._n_components
        row: Tuple[float, ...] = tuple(val for _ in range(self._n_components))
        return tuple(row for _ in range(self._n_components))