import numpy as np
import pytest

from src.ml_training.rl_optimizer import WalkForwardValidator
from src.ml_training.purged_kfold import PurgedKFold
from src.ml_training.expanding_window_validator import ExpandingWindowValidator
from src.ml_training.validation_factory import ValidationFactory
from src.ml_training.models.rl_models import PurgedKFoldConfig, ValidationMode, WalkForwardWindow


class TestL5EndToEnd:
    def test_rolling_validator_with_embargo(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        validator = WalkForwardValidator(train_months=12, val_months=1, embargo_days=5)
        windows = validator.generate_windows(dates)
        assert len(windows) > 0
        for w in windows:
            assert w.embargo_days == 5
            assert w.val_start >= w.train_end

    def test_purged_kfold_full_pipeline(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        config = PurgedKFoldConfig(n_splits=5, embargo_days=5, min_train_days=180)
        pkf = PurgedKFold(config)
        windows = pkf.split(dates)
        assert len(windows) > 0
        for w in windows:
            assert w.embargo_days == 5

    def test_expanding_window_full_pipeline(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        validator = ExpandingWindowValidator(min_train_days=180, val_months=1, embargo_days=5)
        windows = validator.generate_windows(dates)
        assert len(windows) > 0
        for w in windows:
            assert w.embargo_days == 5

    def test_factory_rolling(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        validator = ValidationFactory.create(ValidationMode.ROLLING, train_months=12, val_months=1, embargo_days=5)
        assert isinstance(validator, WalkForwardValidator)
        windows = validator.generate_windows(dates)
        assert len(windows) > 0

    def test_factory_expanding(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        validator = ValidationFactory.create(ValidationMode.EXPANDING, min_train_days=180, val_months=1, embargo_days=5)
        assert isinstance(validator, ExpandingWindowValidator)
        windows = validator.generate_windows(dates)
        assert len(windows) > 0

    def test_factory_purged_kfold(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])
        config = PurgedKFoldConfig(n_splits=5, embargo_days=5, min_train_days=180)
        validator = ValidationFactory.create(ValidationMode.PURGED_KFOLD, config=config)
        assert isinstance(validator, PurgedKFold)
        windows = validator.split(dates)
        assert len(windows) > 0

    def test_all_modes_strict_isolation(self):
        dates = np.array([np.datetime64("2020-01-01") + np.timedelta64(i, "D") for i in range(730)])

        rolling = WalkForwardValidator(train_months=12, val_months=1, embargo_days=5)
        for w in rolling.generate_windows(dates):
            assert w.val_start >= w.train_end

        expanding = ExpandingWindowValidator(min_train_days=180, val_months=1, embargo_days=5)
        for w in expanding.generate_windows(dates):
            assert w.val_start >= w.train_end

        config = PurgedKFoldConfig(n_splits=5, embargo_days=5, min_train_days=180)
        pkf = PurgedKFold(config)
        for w in pkf.split(dates):
            assert w.val_start >= w.train_end