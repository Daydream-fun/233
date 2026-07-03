import datetime
from typing import List

import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rl_models import WalkForwardWindow

logger = setup_logger(__name__)


class ExpandingWindowValidator:
    def __init__(self, min_train_days: int = 180, val_months: int = 1, embargo_days: int = 5):
        self._min_train_days = min_train_days
        self._val_months = val_months
        self._embargo_days = embargo_days

    def generate_windows(self, dates: np.ndarray) -> List[WalkForwardWindow]:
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
            return []

        windows = []
        current_val_start = start_dt + dt.timedelta(days=self._min_train_days)

        while True:
            val_end_dt = current_val_start + dt.timedelta(days=self._val_months * 30)
            if val_end_dt > end_dt:
                break

            train_end_dt = current_val_start - dt.timedelta(days=self._embargo_days)
            if train_end_dt < start_dt:
                current_val_start = val_end_dt
                continue

            windows.append(WalkForwardWindow(
                train_start=str(start_dt.date()),
                train_end=str(train_end_dt.date()),
                val_start=str(current_val_start.date()),
                val_end=str(val_end_dt.date()),
                embargo_days=self._embargo_days,
            ))

            current_val_start = val_end_dt

        return windows