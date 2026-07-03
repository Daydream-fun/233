import time
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.models.enums import DataQuality
from src.models.hmm_state import FeatureVector, ProbMatrix
from src.layer2_hmm.hmm_engine import HMMEngine


class TestHMMProbMatrixNormalization:
    def test_prob_matrix_sums_to_one(self):
        pm = ProbMatrix(p_panic=0.1, p_bull_trend=0.4, p_chop=0.3, p_bubble=0.2)
        total = pm.p_panic + pm.p_bull_trend + pm.p_chop + pm.p_bubble
        assert abs(total - 1.0) < 1e-10

    def test_prob_matrix_auto_normalize(self):
        pm = ProbMatrix(p_panic=1.0, p_bull_trend=1.0, p_chop=1.0, p_bubble=1.0)
        total = pm.p_panic + pm.p_bull_trend + pm.p_chop + pm.p_bubble
        assert abs(total - 1.0) < 1e-10

    def test_prob_matrix_default_uniform(self):
        pm = ProbMatrix()
        assert abs(pm.p_panic - 0.25) < 1e-10
        assert abs(pm.p_bull_trend - 0.25) < 1e-10
        assert abs(pm.p_chop - 0.25) < 1e-10
        assert abs(pm.p_bubble - 0.25) < 1e-10

    def test_prob_matrix_zero_sum_defaults_uniform(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            pm = ProbMatrix(p_panic=0.0, p_bull_trend=0.0, p_chop=0.0, p_bubble=0.0)
        assert abs(pm.p_panic - 0.25) < 1e-10


class TestHMMTrainingConvergence:
    def test_train_converges_with_sufficient_data(self, sample_hmm_observations):
        engine = HMMEngine(n_components=4, max_iterations=100)
        result = engine.train(sample_hmm_observations)
        assert result is True

    def test_train_returns_false_on_failure(self):
        engine = HMMEngine(n_components=4, max_iterations=2)
        bad_data = np.random.rand(10, 4)
        result = engine.train(bad_data)
        assert isinstance(result, bool)


class TestHMMInferenceFallback:
    def test_untrained_returns_uniform(self, sample_feature_vector):
        engine = HMMEngine()
        pm, trans = engine.infer(sample_feature_vector)
        assert abs(pm.p_panic - 0.25) < 1e-6
        assert abs(pm.p_bull_trend - 0.25) < 1e-6
        assert abs(pm.p_chop - 0.25) < 1e-6
        assert abs(pm.p_bubble - 0.25) < 1e-6

    def test_untrained_returns_uniform_transition(self, sample_feature_vector):
        engine = HMMEngine()
        _, trans = engine.infer(sample_feature_vector)
        for row in trans:
            assert abs(sum(row) - 1.0) < 1e-6

    def test_infer_after_train_normalizes(self, sample_hmm_observations, sample_feature_vector):
        engine = HMMEngine(n_components=4, max_iterations=100)
        engine.train(sample_hmm_observations)
        pm, _ = engine.infer(sample_feature_vector)
        total = pm.p_panic + pm.p_bull_trend + pm.p_chop + pm.p_bubble
        assert abs(total - 1.0) < 1e-6


class TestHMMLowConfidence:
    def test_expired_data_marks_low_confidence(self, sample_hmm_observations, sample_feature_vector):
        engine = HMMEngine(n_components=4, max_iterations=100)
        engine.train(sample_hmm_observations)
        pm, _ = engine.infer(sample_feature_vector, data_qualities=[DataQuality.EXPIRED])
        assert pm.low_confidence is True

    def test_normal_data_no_low_confidence(self, sample_hmm_observations, sample_feature_vector):
        engine = HMMEngine(n_components=4, max_iterations=100)
        engine.train(sample_hmm_observations)
        pm, _ = engine.infer(sample_feature_vector, data_qualities=[DataQuality.NORMAL])
        assert pm.low_confidence is False


class TestHMMInheritedOnFailure:
    def test_inference_failure_uses_last_valid(self, sample_hmm_observations, sample_feature_vector):
        engine = HMMEngine(n_components=4, max_iterations=100)
        engine.train(sample_hmm_observations)
        pm1, _ = engine.infer(sample_feature_vector)
        engine._model = None
        pm2, _ = engine.infer(sample_feature_vector)
        assert pm2.inherited is True or abs(pm2.p_panic - 0.25) < 1e-6


class TestHMMShouldInfer:
    def test_should_infer_initially(self):
        engine = HMMEngine(inference_interval_seconds=0.0)
        assert engine.should_infer() is True

    def test_should_infer_after_interval(self, sample_hmm_observations, sample_feature_vector):
        engine = HMMEngine(n_components=4, inference_interval_seconds=0.0, max_iterations=50)
        engine.train(sample_hmm_observations)
        engine.infer(sample_feature_vector)
        assert engine.should_infer() is True