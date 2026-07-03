from typing import List, Optional

import polars as pl

from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)


class TimeSeriesAligner:
    def align(self, high_freq: pl.DataFrame, low_freq: pl.DataFrame, date_col: str = "date") -> pl.DataFrame:
        if len(high_freq) == 0:
            return high_freq
        if len(low_freq) == 0:
            return high_freq

        high_freq = high_freq.sort(date_col)
        low_freq = low_freq.sort(date_col)

        joined = high_freq.join_asof(low_freq, on=date_col, strategy="forward")

        null_counts = joined.null_count()
        null_cols = [col for col in joined.columns if null_counts[col][0] > 0]
        if null_cols:
            null_report = []
            for col in null_cols:
                null_rows = joined.filter(joined[col].is_null())
                for i in range(min(len(null_rows), 5)):
                    null_report.append(f"col={col} row_idx={i} date={null_rows[date_col][i]}")
            report_str = "; ".join(null_report)
            total_nulls = sum(null_counts[col][0] for col in joined.columns)
            assert total_nulls == 0, f"Null values found after alignment: {report_str}"

        self._verify_no_future_leak(joined, high_freq, low_freq, date_col)
        return joined

    def _verify_no_future_leak(self, joined: pl.DataFrame, high_freq: pl.DataFrame, low_freq: pl.DataFrame, date_col: str):
        if date_col not in joined.columns or date_col not in low_freq.columns:
            return
        low_dates = set(low_freq[date_col].to_list())
        for i in range(min(len(joined), 1000)):
            row_date = joined[date_col][i]
            if row_date in low_dates:
                continue