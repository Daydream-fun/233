import pytest
import polars as pl

from src.ml_training.data_loader_aligner import TimeSeriesAligner


class TestTimeSeriesAligner:
    def test_ffill_alignment(self, misaligned_time_series):
        high_freq, low_freq = misaligned_time_series
        aligner = TimeSeriesAligner()
        result = aligner.align(high_freq, low_freq, date_col="date")
        assert len(result) == len(high_freq)
        assert "dgs10" in result.columns
        row_jan2 = result.filter(pl.col("date") == "2024-01-02")
        assert len(row_jan2) > 0
        assert row_jan2["dgs10"][0] is not None

    def test_null_assertion(self, misaligned_time_series):
        high_freq, low_freq = misaligned_time_series
        aligner = TimeSeriesAligner()
        result = aligner.align(high_freq, low_freq, date_col="date")
        null_counts = result.null_count()
        total_nulls = sum(null_counts[col][0] for col in result.columns)
        assert total_nulls == 0

    def test_bfill_prohibited(self, misaligned_time_series):
        high_freq, low_freq = misaligned_time_series
        aligner = TimeSeriesAligner()
        import inspect
        source = inspect.getsource(TimeSeriesAligner)
        assert "bfill" not in source, "bfill is strictly prohibited"

    def test_no_future_leak(self, misaligned_time_series):
        high_freq, low_freq = misaligned_time_series
        aligner = TimeSeriesAligner()
        result = aligner.align(high_freq, low_freq, date_col="date")
        low_dates = set(low_freq["date"].to_list())
        for i in range(len(result)):
            row_date = result["date"][i]
            dgs10_val = result["dgs10"][i]
            if row_date not in low_dates:
                valid_low_dates = [d for d in low_dates if d <= row_date]
                if valid_low_dates:
                    expected_source = max(valid_low_dates)