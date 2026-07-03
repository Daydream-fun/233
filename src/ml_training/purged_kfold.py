import datetime
from typing import List

import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rl_models import PurgedKFoldConfig, WalkForwardWindow

logger = setup_logger(__name__)


class PurgedKFold:
    def __init__(self, config: PurgedKFoldConfig = None):
        self._config = config or PurgedKFoldConfig()

    def split(self, dates: np.ndarray) -> List[WalkForwardWindow]:
        if len(dates) == 0:
            return []

        sorted_dates = np.sort(dates)

        import datetime as dt
        start_str = str(sorted_dates[0])
        end_str = str(sorted_dates[-1])

        try:
            start_dt = dt.datetime.strptime(start_str, "%Y-%m-%d")
            end_dt = dt.datetime.strptime(end_str, "%Y-%m-%d")
        except ValueError:
            start_dt = sorted_dates[0] if not isinstance(sorted_dates[0], str) else dt.datetime.now()
            end_dt = sorted_dates[-1] if not isinstance(sorted_dates[-1], str) else dt.datetime.now()

        total_days = (end_dt - start_dt).days
        if total_days <= 0:
            return []

        fold_size_days = total_days // self._config.n_splits
        if fold_size_days == 0:
            return []

        windows = []
        for i in range(self._config.n_splits):
            val_start_dt = start_dt + dt.timedelta(days=i * fold_size_days)
            val_end_dt = start_dt + dt.timedelta(days=(i + 1) * fold_size_days)

            if i == self._config.n_splits - 1:
                val_end_dt = end_dt

            train_end_dt = val_start_dt - dt.timedelta(days=self._config.embargo_days)
            train_start_dt = start_dt

            train_days = (train_end_dt - train_start_dt).days
            if train_days < self._config.min_train_days:
                logger.warn("purged_kfold_skip_insufficient_train", fold=i, train_days=train_days)
                continue

            if train_end_dt <= train_start_dt:
                continue

            windows.append(WalkForwardWindow(
                train_start=str(train_start_dt.date()),
                train_end=str(train_end_dt.date()),
                val_start=str(val_start_dt.date()),
                val_end=str(val_end_dt.date()),
                embargo_days=self._config.embargo_days,
            ))

        return windows