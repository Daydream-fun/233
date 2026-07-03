import time
from datetime import datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from src.infrastructure.persistence import PersistenceStore


@pytest.fixture
def store(tmp_path: Path):
    s = PersistenceStore(
        sqlite_path=str(tmp_path / "test.db"),
        parquet_dir=str(tmp_path / "parquet"),
        audit_log_dir=str(tmp_path / "logs"),
        data_retention_days=180,
        audit_retention_days=90,
    )
    yield s
    s.close()


class TestPolarsWriteParquet:

    def test_save_and_load_polars_dataframe(self, store: PersistenceStore, tmp_path: Path):
        df = pl.DataFrame({
            "timestamp": [1.0, 2.0, 3.0],
            "price": [100.0, 101.0, 102.0],
        })
        store.save_timeseries("test_table", df)
        loaded = store.load_timeseries("test_table")
        assert loaded.shape[0] == 3
        assert "price" in loaded.columns
        assert loaded["price"].to_list() == [100.0, 101.0, 102.0]

    def test_save_pandas_dataframe_converted(self, store: PersistenceStore, tmp_path: Path):
        import pandas as pd
        pdf = pd.DataFrame({
            "timestamp": [1.0, 2.0],
            "price": [50.0, 51.0],
        })
        store.save_timeseries("pd_table", pdf)
        loaded = store.load_timeseries("pd_table")
        assert loaded.shape[0] == 2
        assert isinstance(loaded, pl.DataFrame)

    def test_empty_dataframe_skipped(self, store: PersistenceStore, tmp_path: Path):
        df = pl.DataFrame({"timestamp": [], "price": []})
        store.save_timeseries("empty_table", df)
        loaded = store.load_timeseries("empty_table")
        assert loaded.is_empty()


class TestSameDayDedup:

    def test_dedup_same_day(self, store: PersistenceStore, tmp_path: Path):
        df1 = pl.DataFrame({
            "timestamp": [1.0, 2.0],
            "price": [100.0, 101.0],
        })
        df2 = pl.DataFrame({
            "timestamp": [2.0, 3.0],
            "price": [101.0, 102.0],
        })
        store.save_timeseries("dedup_table", df1)
        store.save_timeseries("dedup_table", df2)
        loaded = store.load_timeseries("dedup_table")
        timestamps = loaded["timestamp"].to_list()
        assert timestamps.count(2.0) == 1
        assert loaded.shape[0] == 3


class TestJoinAsofAlignment:

    def test_align_two_tables(self, store: PersistenceStore, tmp_path: Path):
        t1 = pl.DataFrame({
            "timestamp": [1.0, 2.0, 3.0, 4.0],
            "price": [100.0, 101.0, 102.0, 103.0],
        })
        t2 = pl.DataFrame({
            "timestamp": [1.5, 2.5, 3.5],
            "volume": [500.0, 600.0, 700.0],
        })
        result = store.align_timeseries({"price_table": t1, "vol_table": t2}, on="timestamp")
        assert "price" in result.columns
        assert "volume" in result.columns
        assert result.shape[0] == 4

    def test_align_preserves_nan_no_bfill(self, store: PersistenceStore, tmp_path: Path):
        t1 = pl.DataFrame({
            "timestamp": [1.0, 5.0],
            "price": [100.0, 105.0],
        })
        t2 = pl.DataFrame({
            "timestamp": [3.0],
            "volume": [500.0],
        })
        result = store.align_timeseries({"price_t": t1, "vol_t": t2}, on="timestamp")
        vol_at_ts1 = result.filter(pl.col("timestamp") == 1.0)["volume"][0]
        assert vol_at_ts1 is None

    def test_align_empty_tables(self, store: PersistenceStore, tmp_path: Path):
        result = store.align_timeseries({}, on="timestamp")
        assert result.is_empty()


class TestBfillProhibition:

    def test_no_bfill_assertion_class_attribute(self):
        assert PersistenceStore._NO_BFILL_ASSERTION is True

    def test_align_does_not_use_bfill(self, store: PersistenceStore, tmp_path: Path):
        t1 = pl.DataFrame({
            "timestamp": [1.0, 2.0, 3.0],
            "price": [10.0, 20.0, 30.0],
        })
        t2 = pl.DataFrame({
            "timestamp": [2.5],
            "volume": [999.0],
        })
        result = store.align_timeseries({"p": t1, "v": t2}, on="timestamp")
        row_ts1 = result.filter(pl.col("timestamp") == 1.0)
        vol_val = row_ts1["volume"][0]
        assert vol_val is None


class TestLoadTimeseries:

    def test_load_with_date_filter(self, store: PersistenceStore, tmp_path: Path):
        df = pl.DataFrame({
            "timestamp": [1.0, 2.0],
            "price": [100.0, 101.0],
        })
        store.save_timeseries("filter_table", df)
        loaded = store.load_timeseries("filter_table", start_date="19700101")
        assert loaded.shape[0] == 2

    def test_load_nonexistent_table(self, store: PersistenceStore, tmp_path: Path):
        loaded = store.load_timeseries("no_such_table")
        assert loaded.is_empty()