from typing import Union

from src.ml_training.models.rl_models import ValidationMode, PurgedKFoldConfig
from src.ml_training.rl_optimizer import WalkForwardValidator
from src.ml_training.purged_kfold import PurgedKFold
from src.ml_training.expanding_window_validator import ExpandingWindowValidator


class ValidationFactory:
    @staticmethod
    def create(mode: ValidationMode, **kwargs) -> Union[WalkForwardValidator, ExpandingWindowValidator, PurgedKFold]:
        if mode == ValidationMode.ROLLING:
            return WalkForwardValidator(
                train_months=kwargs.get("train_months", 6),
                val_months=kwargs.get("val_months", 1),
                embargo_days=kwargs.get("embargo_days", 0),
            )
        elif mode == ValidationMode.EXPANDING:
            return ExpandingWindowValidator(
                min_train_days=kwargs.get("min_train_days", 180),
                val_months=kwargs.get("val_months", 1),
                embargo_days=kwargs.get("embargo_days", 5),
            )
        elif mode == ValidationMode.PURGED_KFOLD:
            config = PurgedKFoldConfig(
                n_splits=kwargs.get("n_splits", 5),
                embargo_days=kwargs.get("embargo_days", 5),
                min_train_days=kwargs.get("min_train_days", 180),
            )
            return PurgedKFold(config=config)
        else:
            raise ValueError(f"Unknown ValidationMode: {mode}")