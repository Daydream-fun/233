import time
from pathlib import Path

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


class TestDoomHedgePutsTable:

    def test_save_and_query_doom_hedge_put(self, store: PersistenceStore):
        data = {
            "symbol": "BTC-USD-95000-P",
            "strike": 95000.0,
            "delta": -0.05,
            "cost": 1.5,
            "purchase_time": time.time(),
            "schema_version": "1.0",
        }
        store.save_doom_hedge_put(data)
        results = store.query_doom_hedge_puts()
        assert len(results) == 1
        assert results[0]["symbol"] == "BTC-USD-95000-P"
        assert results[0]["strike"] == 95000.0
        assert results[0]["delta"] == -0.05
        assert results[0]["cost"] == 1.5
        assert results[0]["schema_version"] == "1.0"

    def test_query_doom_hedge_puts_with_time_range(self, store: PersistenceStore):
        ts1 = time.time() - 100
        ts2 = time.time()
        store.save_doom_hedge_put({
            "symbol": "P1",
            "strike": 90000.0,
            "delta": -0.03,
            "cost": 1.0,
            "purchase_time": ts1,
        })
        store.save_doom_hedge_put({
            "symbol": "P2",
            "strike": 95000.0,
            "delta": -0.05,
            "cost": 2.0,
            "purchase_time": ts2,
        })
        results = store.query_doom_hedge_puts(start_ts=ts1 - 1, end_ts=ts1 + 1)
        assert len(results) == 1
        assert results[0]["symbol"] == "P1"

    def test_query_doom_hedge_puts_start_only(self, store: PersistenceStore):
        ts = time.time()
        store.save_doom_hedge_put({
            "symbol": "P3",
            "strike": 97000.0,
            "delta": -0.04,
            "cost": 1.8,
            "purchase_time": ts,
        })
        results = store.query_doom_hedge_puts(start_ts=ts - 1)
        assert len(results) == 1

    def test_query_doom_hedge_puts_end_only(self, store: PersistenceStore):
        ts = time.time()
        store.save_doom_hedge_put({
            "symbol": "P4",
            "strike": 98000.0,
            "delta": -0.06,
            "cost": 2.5,
            "purchase_time": ts,
        })
        results = store.query_doom_hedge_puts(end_ts=ts + 1)
        assert len(results) == 1

    def test_multiple_doom_hedge_puts(self, store: PersistenceStore):
        for i in range(5):
            store.save_doom_hedge_put({
                "symbol": f"P_{i}",
                "strike": 90000.0 + i * 1000,
                "delta": -0.01 * (i + 1),
                "cost": 1.0 + i * 0.5,
                "purchase_time": time.time() + i,
            })
        results = store.query_doom_hedge_puts()
        assert len(results) == 5


class TestStartupChecksTable:

    def test_save_and_query_startup_check(self, store: PersistenceStore):
        data = {
            "timestamp": time.time(),
            "step_name": "redis_connection",
            "passed": True,
            "error_message": None,
            "duration_ms": 12.5,
            "schema_version": "1.0",
        }
        store.save_startup_check(data)
        results = store.query_startup_checks()
        assert len(results) == 1
        assert results[0]["step_name"] == "redis_connection"
        assert results[0]["passed"] is True
        assert results[0]["error_message"] is None
        assert results[0]["duration_ms"] == 12.5

    def test_save_failed_startup_check(self, store: PersistenceStore):
        data = {
            "timestamp": time.time(),
            "step_name": "okx_ws",
            "passed": False,
            "error_message": "Connection refused",
            "duration_ms": 5003.2,
        }
        store.save_startup_check(data)
        results = store.query_startup_checks()
        assert len(results) == 1
        assert results[0]["passed"] is False
        assert results[0]["error_message"] == "Connection refused"

    def test_query_startup_checks_with_time_range(self, store: PersistenceStore):
        ts1 = time.time() - 50
        ts2 = time.time()
        store.save_startup_check({
            "timestamp": ts1,
            "step_name": "step_a",
            "passed": True,
        })
        store.save_startup_check({
            "timestamp": ts2,
            "step_name": "step_b",
            "passed": False,
            "error_message": "timeout",
        })
        results = store.query_startup_checks(start_ts=ts1 - 1, end_ts=ts1 + 1)
        assert len(results) == 1
        assert results[0]["step_name"] == "step_a"

    def test_query_startup_checks_start_only(self, store: PersistenceStore):
        ts = time.time()
        store.save_startup_check({
            "timestamp": ts,
            "step_name": "step_c",
            "passed": True,
        })
        results = store.query_startup_checks(start_ts=ts - 1)
        assert len(results) == 1

    def test_query_startup_checks_end_only(self, store: PersistenceStore):
        ts = time.time()
        store.save_startup_check({
            "timestamp": ts,
            "step_name": "step_d",
            "passed": True,
        })
        results = store.query_startup_checks(end_ts=ts + 1)
        assert len(results) == 1


class TestSchemaVersionBackwardCompat:

    def test_doom_hedge_default_schema_version(self, store: PersistenceStore):
        store.save_doom_hedge_put({
            "symbol": "BTC-USD-90000-P",
            "strike": 90000.0,
            "delta": -0.02,
            "cost": 0.8,
            "purchase_time": time.time(),
        })
        results = store.query_doom_hedge_puts()
        assert results[0]["schema_version"] == "1.0"

    def test_startup_check_default_schema_version(self, store: PersistenceStore):
        store.save_startup_check({
            "timestamp": time.time(),
            "step_name": "default_sv",
            "passed": True,
        })
        results = store.query_startup_checks()
        assert results[0]["schema_version"] == "1.0"

    def test_explicit_schema_version(self, store: PersistenceStore):
        store.save_doom_hedge_put({
            "symbol": "BTC-USD-85000-P",
            "strike": 85000.0,
            "delta": -0.01,
            "cost": 0.5,
            "purchase_time": time.time(),
            "schema_version": "2.0",
        })
        results = store.query_doom_hedge_puts()
        assert results[0]["schema_version"] == "2.0"

    def test_existing_tables_still_have_schema_version(self, store: PersistenceStore):
        store.save_hmm_result({
            "timestamp": time.time(),
            "current_regime": "chop",
            "confidence": 0.6,
            "schema_version": "1.0",
        })
        results = store.query_hmm_history(0, time.time() + 1)
        assert len(results) == 1
        assert results[0]["schema_version"] == "1.0"


class TestNewTableCreation:

    def test_tables_created_on_init(self, tmp_path: Path):
        import sqlite3
        s = PersistenceStore(
            sqlite_path=str(tmp_path / "new.db"),
            parquet_dir=str(tmp_path / "parquet"),
            audit_log_dir=str(tmp_path / "logs"),
        )
        conn = sqlite3.connect(str(tmp_path / "new.db"))
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('doom_hedge_puts', 'startup_checks')"
        )
        tables = {row[0] for row in cursor.fetchall()}
        conn.close()
        assert "doom_hedge_puts" in tables
        assert "startup_checks" in tables
        s.close()

    def test_doom_hedge_puts_columns(self, tmp_path: Path):
        import sqlite3
        s = PersistenceStore(
            sqlite_path=str(tmp_path / "cols.db"),
            parquet_dir=str(tmp_path / "parquet"),
            audit_log_dir=str(tmp_path / "logs"),
        )
        conn = sqlite3.connect(str(tmp_path / "cols.db"))
        cursor = conn.execute("PRAGMA table_info(doom_hedge_puts)")
        columns = {row[1] for row in cursor.fetchall()}
        conn.close()
        expected = {"id", "symbol", "strike", "delta", "cost", "purchase_time", "schema_version"}
        assert expected == columns
        s.close()

    def test_startup_checks_columns(self, tmp_path: Path):
        import sqlite3
        s = PersistenceStore(
            sqlite_path=str(tmp_path / "cols2.db"),
            parquet_dir=str(tmp_path / "parquet"),
            audit_log_dir=str(tmp_path / "logs"),
        )
        conn = sqlite3.connect(str(tmp_path / "cols2.db"))
        cursor = conn.execute("PRAGMA table_info(startup_checks)")
        columns = {row[1] for row in cursor.fetchall()}
        conn.close()
        expected = {"id", "timestamp", "step_name", "passed", "error_message", "duration_ms", "schema_version"}
        assert expected == columns
        s.close()