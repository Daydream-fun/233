import numpy as np
import pytest

from src.ml_training.train_hmm import HMMRandomRestarts, PhysicalLabelMapper


class TestHMMTraining:
    def test_random_restarts_count(self, extreme_feature_data):
        trainer = HMMRandomRestarts(n_restarts=20, max_workers=1)
        result = trainer.train(extreme_feature_data)
        assert result["n_restarts"] >= 20

    def test_four_state_output(self, extreme_feature_data):
        trainer = HMMRandomRestarts(n_restarts=5, max_workers=1)
        result = trainer.train(extreme_feature_data)
        means = np.array(result["model_params"]["means"])
        assert means.shape[0] == 4

    def test_label_mapping_determinism(self, extreme_feature_data):
        mapper = PhysicalLabelMapper()
        trainer = HMMRandomRestarts(n_restarts=5, max_workers=1)
        result = trainer.train(extreme_feature_data)
        means = np.array(result["model_params"]["means"])
        map1 = mapper.map_labels(means)
        map2 = mapper.map_labels(means)
        assert map1 == map2

    def test_extreme_classification(self, extreme_feature_data):
        mapper = PhysicalLabelMapper()
        trainer = HMMRandomRestarts(n_restarts=5, max_workers=1)
        result = trainer.train(extreme_feature_data)
        means = np.array(result["model_params"]["means"])
        label_map = mapper.map_labels(means)
        labels = list(label_map.values())
        assert "panic" in labels
        assert "bull_trend" in labels
        assert "chop" in labels
        assert "bubble" in labels

    def test_insufficient_data_rejection(self):
        small_data = np.random.randn(100, 2)
        trainer = HMMRandomRestarts(n_restarts=2, max_workers=1)
        with pytest.raises(ValueError, match="Insufficient data"):
            trainer.train(small_data)