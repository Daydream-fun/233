import numpy as np
import pytest

from src.ml_training.train_hmm import PhysicalLabelMapper, HMMRandomRestarts, HMMModelSerializer
from src.ml_training.label_switching_detector import LabelSwitchingDetector
from src.ml_training.models.hmm_models import HMMModelArtifact, HMMModelParams, RestartResult, LabelSwitchingReport


class TestL2EndToEnd:
    def test_mapper_confidence_to_artifact(self):
        means = np.array([[0.2, 0.5], [0.8, 1.5], [1.5, 2.5], [2.5, 3.5]])
        feature_names = ["IV", "MVRV"]
        mapper = PhysicalLabelMapper()
        labels = mapper.map_labels(means, feature_names)
        labels_with_conf = mapper.map_labels_with_confidence(means, feature_names)

        assert len(labels) == 4
        assert len(labels_with_conf) == 4
        for state_id, (label, conf) in labels_with_conf.items():
            assert labels[state_id] == label
            assert 0.0 <= conf <= 1.0

    def test_restarts_aggregation_to_label_switching(self):
        np.random.seed(42)
        n_samples = 400
        features = np.column_stack([
            np.random.randn(n_samples) * 0.3 + 1.0,
            np.random.randn(n_samples) * 0.2 + 2.0,
        ])

        restarts = HMMRandomRestarts(n_components=4, n_restarts=3)
        result = restarts.train(features)

        assert "all_results" in result
        assert "label_switching_report" in result
        assert isinstance(result["label_switching_report"], LabelSwitchingReport)
        assert result["label_switching_report"].n_restarts == 3

    def test_artifact_with_confidence(self):
        means = np.array([[0.2, 0.5], [0.8, 1.5], [1.5, 2.5], [2.5, 3.5]])
        feature_names = ["IV", "MVRV"]
        mapper = PhysicalLabelMapper()
        labels_with_conf = mapper.map_labels_with_confidence(means, feature_names)
        label_confidence = {k: v[1] for k, v in labels_with_conf.items()}

        model_params = HMMModelParams(
            n_components=4,
            means=tuple(tuple(row) for row in means.tolist()),
            transmat=((0.25, 0.25, 0.25, 0.25),) * 4,
            covars=tuple(tuple(tuple(row) for row in np.eye(2).tolist()) for _ in range(4)),
            startprob=(0.25, 0.25, 0.25, 0.25),
        )
        artifact = HMMModelArtifact(
            model_params=model_params,
            label_map={0: "crisis", 1: "neutral", 2: "bull", 3: "euphoria"},
            feature_names=feature_names,
            label_confidence=label_confidence,
        )
        assert len(artifact.label_confidence) == 4
        for v in artifact.label_confidence.values():
            assert 0.0 <= v <= 1.0

    def test_label_switching_detector_consistency(self):
        results = [
            RestartResult(seed=1, converged=True, log_likelihood=-100.0,
                          model_params=None, label_map={0: "crisis", 1: "neutral", 2: "bull"}),
            RestartResult(seed=2, converged=True, log_likelihood=-95.0,
                          model_params=None, label_map={0: "crisis", 1: "neutral", 2: "bull"}),
            RestartResult(seed=3, converged=True, log_likelihood=-90.0,
                          model_params=None, label_map={0: "bull", 1: "crisis", 2: "neutral"}),
        ]
        detector = LabelSwitchingDetector()
        report = detector.detect(results, n_components=3)
        assert report.n_restarts == 3
        assert report.n_converged == 3
        assert 0.0 <= report.label_consistency_score <= 1.0
        assert len(report.detected_switches) > 0

    def test_mapper_backward_compat(self):
        means = np.array([[0.2, 0.5], [0.8, 1.5], [1.5, 2.5], [2.5, 3.5]])
        feature_names = ["IV", "MVRV"]
        mapper = PhysicalLabelMapper()
        labels = mapper.map_labels(means, feature_names)
        assert isinstance(labels, dict)
        assert all(isinstance(v, str) for v in labels.values())