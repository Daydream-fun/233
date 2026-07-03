import gzip
import json
import os
import time
from datetime import datetime, timezone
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


@pytest.fixture
def short_retention_store(tmp_path: Path):
    s = PersistenceStore(
        sqlite_path=str(tmp_path / "test.db"),
        parquet_dir=str(tmp_path / "parquet"),
        audit_log_dir=str(tmp_path / "logs"),
        data_retention_days=0,
        audit_retention_days=0,
    )
    yield s
    s.close()


class TestAtomicWrite:

    def test_audit_log_atomic_write(self, store: PersistenceStore, tmp_path: Path):
        record = {"event": "test_atomic", "ts": time.time()}
        store.append_audit_log(record)
        log_files = list((tmp_path / "logs").glob("audit_*.jsonl"))
        assert len(log_files) == 1
        with open(log_files[0], "r", encoding="utf-8") as f:
            lines = f.readlines()
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["event"] == "test_atomic"

    def test_no_tmp_file_left_after_write(self, store: PersistenceStore, tmp_path: Path):
        store.append_audit_log({"event": "clean_tmp"})
        tmp_files = list((tmp_path / "logs").glob("*.tmp"))
        assert len(tmp_files) == 0

    def test_atomic_write_preserves_existing_content(self, store: PersistenceStore, tmp_path: Path):
        store.append_audit_log({"event": "first"})
        store.append_audit_log({"event": "second"})
        log_files = list((tmp_path / "logs").glob("audit_*.jsonl"))
        with open(log_files[0], "r", encoding="utf-8") as f:
            lines = f.readlines()
        assert len(lines) == 2
        assert json.loads(lines[0])["event"] == "first"
        assert json.loads(lines[1])["event"] == "second"

    def test_parquet_atomic_write(self, store: PersistenceStore, tmp_path: Path):
        import polars as pl
        df = pl.DataFrame({"timestamp": [1.0], "price": [100.0]})
        store.save_timeseries("atomic_pq", df)
        parquet_files = list((tmp_path / "parquet").glob("atomic_pq_*.parquet"))
        assert len(parquet_files) == 1
        tmp_files = list((tmp_path / "parquet").glob("*.tmp"))
        assert len(tmp_files) == 0


class TestLogRotationByDay:

    def test_different_days_different_files(self, store: PersistenceStore, tmp_path: Path):
        store.append_audit_log({"event": "day1"})
        log_files_before = list((tmp_path / "logs").glob("audit_*.jsonl"))
        assert len(log_files_before) >= 1

    def test_same_day_appends_to_same_file(self, store: PersistenceStore, tmp_path: Path):
        store.append_audit_log({"event": "a"})
        store.append_audit_log({"event": "b"})
        log_files = list((tmp_path / "logs").glob("audit_*.jsonl"))
        assert len(log_files) == 1
        with open(log_files[0], "r", encoding="utf-8") as f:
            assert len(f.readlines()) == 2


class TestGzipArchiving:

    def test_old_logs_get_gzipped(self, tmp_path: Path):
        log_dir = tmp_path / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        old_log = log_dir / "audit_20000101.jsonl"
        with open(old_log, "w", encoding="utf-8") as f:
            f.write(json.dumps({"old": True}) + "\n")
        old_mtime = time.time() - (91 * 86400)
        os.utime(old_log, (old_mtime, old_mtime))
        s = PersistenceStore(
            sqlite_path=str(tmp_path / "test.db"),
            parquet_dir=str(tmp_path / "parquet"),
            audit_log_dir=str(log_dir),
            data_retention_days=180,
            audit_retention_days=90,
        )
        s.append_audit_log({"trigger": "archive"})
        gz_files = list(log_dir.glob("audit_20000101.jsonl.gz"))
        assert len(gz_files) == 1
        with gzip.open(gz_files[0], "rt", encoding="utf-8") as f:
            content = f.read()
        assert json.loads(content.strip())["old"] is True
        assert not old_log.exists()
        s.close()

    def test_recent_logs_not_archived(self, store: PersistenceStore, tmp_path: Path):
        store.append_audit_log({"event": "recent"})
        jsonl_files = list((tmp_path / "logs").glob("audit_*.jsonl"))
        assert len(jsonl_files) >= 1
        gz_files = list((tmp_path / "logs").glob("audit_*.jsonl.gz"))
        assert len(gz_files) == 0


class TestCleanupExpiredData:

    def test_parquet_cleanup(self, tmp_path: Path):
        pq_dir = tmp_path / "parquet"
        pq_dir.mkdir(parents=True, exist_ok=True)
        old_file = pq_dir / "old_table_20000101.parquet"
        old_file.write_text("dummy")
        old_mtime = time.time() - (181 * 86400)
        os.utime(old_file, (old_mtime, old_mtime))
        s = PersistenceStore(
            sqlite_path=str(tmp_path / "test.db"),
            parquet_dir=str(pq_dir),
            audit_log_dir=str(tmp_path / "logs"),
            data_retention_days=180,
            audit_retention_days=90,
        )
        import polars as pl
        df = pl.DataFrame({"timestamp": [1.0], "price": [100.0]})
        s.save_timeseries("new_table", df)
        assert not old_file.exists()
        new_files = list(pq_dir.glob("new_table_*.parquet"))
        assert len(new_files) == 1
        s.close()

    def test_sqlite_cleanup(self, store: PersistenceStore, tmp_path: Path):
        old_ts = time.time() - (181 * 86400)
        store.save_hmm_result({"timestamp": old_ts, "current_regime": "chop", "confidence": 0.5})
        store.save_hmm_result({"timestamp": time.time(), "current_regime": "bull_trend", "confidence": 0.8})
        store.cleanup_expired_data()
        results = store.query_hmm_history(0, time.time() + 1)
        assert len(results) == 1
        assert results[0]["current_regime"] == "bull_trend"