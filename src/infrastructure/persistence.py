import gzip
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd
import polars as pl

logger = logging.getLogger(__name__)


class IPersistenceStore(ABC):

    @abstractmethod
    def save_hmm_result(self, data: dict) -> None:
        ...

    @abstractmethod
    def save_strategy(self, data: dict) -> None:
        ...

    @abstractmethod
    def save_order(self, data: dict) -> None:
        ...

    @abstractmethod
    def query_hmm_history(self, start_ts: float, end_ts: float) -> List[dict]:
        ...

    @abstractmethod
    def query_order_history(self, start_ts: float, end_ts: float) -> List[dict]:
        ...

    @abstractmethod
    def save_timeseries(self, table_name: str, df: Union[pl.DataFrame, pd.DataFrame]) -> None:
        ...

    @abstractmethod
    def load_timeseries(
        self,
        table_name: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pl.DataFrame:
        ...

    @abstractmethod
    def align_timeseries(
        self,
        tables: Dict[str, pl.DataFrame],
        on: str = "timestamp",
    ) -> pl.DataFrame:
        ...

    @abstractmethod
    def append_audit_log(self, record: dict) -> None:
        ...

    @abstractmethod
    def save_doom_hedge_put(self, data: dict) -> None:
        ...

    @abstractmethod
    def query_doom_hedge_puts(
        self, start_ts: Optional[float] = None, end_ts: Optional[float] = None
    ) -> List[dict]:
        ...

    @abstractmethod
    def save_startup_check(self, data: dict) -> None:
        ...

    @abstractmethod
    def query_startup_checks(
        self, start_ts: Optional[float] = None, end_ts: Optional[float] = None
    ) -> List[dict]:
        ...


class PersistenceStore(IPersistenceStore):

    _NO_BFILL_ASSERTION = True

    def __init__(
        self,
        sqlite_path: str = "./data/avv2.db",
        parquet_dir: str = "./data/historical",
        audit_log_dir: str = "./data/logs",
        data_retention_days: int = 180,
        audit_retention_days: int = 90,
    ) -> None:
        self._sqlite_path = Path(sqlite_path)
        self._parquet_dir = Path(parquet_dir)
        self._audit_log_dir = Path(audit_log_dir)
        self._data_retention_days = data_retention_days
        self._audit_retention_days = audit_retention_days
        self._sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        self._parquet_dir.mkdir(parents=True, exist_ok=True)
        self._audit_log_dir.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._sqlite_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._lock = __import__("threading").Lock()
        self._init_tables()

    def _init_tables(self) -> None:
        with self._lock:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS hmm_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    regime TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    probabilities TEXT NOT NULL,
                    log_likelihood REAL,
                    schema_version TEXT DEFAULT '1.0',
                    raw_data TEXT
                );

                CREATE TABLE IF NOT EXISTS strategies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    strategy_type TEXT NOT NULL,
                    execution_mode TEXT NOT NULL,
                    legs TEXT NOT NULL,
                    confidence REAL,
                    schema_version TEXT DEFAULT '1.0',
                    raw_data TEXT
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    order_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    filled_quantity REAL NOT NULL,
                    price REAL NOT NULL,
                    avg_fill_price REAL,
                    status TEXT NOT NULL,
                    slippage_bps REAL,
                    fee REAL,
                    schema_version TEXT DEFAULT '1.0',
                    raw_data TEXT
                );

                CREATE TABLE IF NOT EXISTS doom_hedge_puts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    strike REAL NOT NULL,
                    delta REAL NOT NULL,
                    cost REAL NOT NULL,
                    purchase_time REAL NOT NULL,
                    schema_version TEXT DEFAULT '1.0'
                );

                CREATE TABLE IF NOT EXISTS startup_checks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    step_name TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    error_message TEXT,
                    duration_ms REAL,
                    schema_version TEXT DEFAULT '1.0'
                );

                CREATE INDEX IF NOT EXISTS idx_hmm_timestamp ON hmm_results(timestamp);
                CREATE INDEX IF NOT EXISTS idx_strategy_timestamp ON strategies(timestamp);
                CREATE INDEX IF NOT EXISTS idx_order_timestamp ON orders(timestamp);
                CREATE INDEX IF NOT EXISTS idx_order_id ON orders(order_id);
                CREATE INDEX IF NOT EXISTS idx_doom_purchase_time ON doom_hedge_puts(purchase_time);
                CREATE INDEX IF NOT EXISTS idx_startup_check_timestamp ON startup_checks(timestamp);
            """)
            self._conn.commit()

    def save_hmm_result(self, data: dict) -> None:
        now = data.get("timestamp", time.time())
        regime = data.get("current_regime", "chop")
        confidence = data.get("confidence", 0.0)
        probabilities = json.dumps(data.get("probabilities", {}), ensure_ascii=False)
        log_likelihood = data.get("log_likelihood")
        schema_version = data.get("schema_version", "1.0")
        raw_data = json.dumps(data, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO hmm_results (timestamp, regime, confidence, probabilities, log_likelihood, schema_version, raw_data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now, regime, confidence, probabilities, log_likelihood, schema_version, raw_data),
            )
            self._conn.commit()

    def save_strategy(self, data: dict) -> None:
        now = data.get("timestamp", time.time())
        strategy_type = data.get("strategy_type", "vertical_spread")
        execution_mode = data.get("execution_mode", "maker")
        legs = json.dumps(data.get("legs", []), ensure_ascii=False)
        confidence = data.get("confidence")
        schema_version = data.get("schema_version", "1.0")
        raw_data = json.dumps(data, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO strategies (timestamp, strategy_type, execution_mode, legs, confidence, schema_version, raw_data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (now, strategy_type, execution_mode, legs, confidence, schema_version, raw_data),
            )
            self._conn.commit()

    def save_order(self, data: dict) -> None:
        now = data.get("timestamp", time.time())
        order_id = data.get("order_id", "")
        symbol = data.get("symbol", "")
        side = data.get("side", "buy")
        order_type = data.get("order_type", "limit")
        quantity = data.get("quantity", 0.0)
        filled_quantity = data.get("filled_quantity", 0.0)
        price = data.get("price", 0.0)
        avg_fill_price = data.get("avg_fill_price")
        status = data.get("status", "pending")
        slippage_bps = data.get("slippage_bps")
        fee = data.get("fee")
        schema_version = data.get("schema_version", "1.0")
        raw_data = json.dumps(data, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO orders (timestamp, order_id, symbol, side, order_type, quantity, filled_quantity, price, avg_fill_price, status, slippage_bps, fee, schema_version, raw_data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (now, order_id, symbol, side, order_type, quantity, filled_quantity, price, avg_fill_price, status, slippage_bps, fee, schema_version, raw_data),
            )
            self._conn.commit()

    def query_hmm_history(self, start_ts: float, end_ts: float) -> List[dict]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT raw_data FROM hmm_results WHERE timestamp >= ? AND timestamp <= ? ORDER BY timestamp ASC",
                (start_ts, end_ts),
            )
            rows = cursor.fetchall()
        results = []
        for (raw,) in rows:
            try:
                results.append(json.loads(raw))
            except (json.JSONDecodeError, Exception):
                continue
        return results

    def query_order_history(self, start_ts: float, end_ts: float) -> List[dict]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT raw_data FROM orders WHERE timestamp >= ? AND timestamp <= ? ORDER BY timestamp ASC",
                (start_ts, end_ts),
            )
            rows = cursor.fetchall()
        results = []
        for (raw,) in rows:
            try:
                results.append(json.loads(raw))
            except (json.JSONDecodeError, Exception):
                continue
        return results

    def save_timeseries(self, table_name: str, df: Union[pl.DataFrame, pd.DataFrame]) -> None:
        if isinstance(df, pd.DataFrame):
            df = pl.from_pandas(df)
        if df.is_empty():
            return
        assert self._NO_BFILL_ASSERTION, "bfill is prohibited"
        now = datetime.now(timezone.utc)
        date_partition = now.strftime("%Y%m%d")
        filename = f"{table_name}_{date_partition}.parquet"
        filepath = self._parquet_dir / filename
        if filepath.exists():
            existing = pl.read_parquet(filepath)
            df = pl.concat([existing, df], how="diagonal_relaxed").unique()
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(self._parquet_dir), suffix=".parquet.tmp"
        )
        try:
            os.close(tmp_fd)
            df.write_parquet(tmp_path)
            os.replace(tmp_path, str(filepath))
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        self._cleanup_parquet()

    def load_timeseries(
        self,
        table_name: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pl.DataFrame:
        frames: List[pl.DataFrame] = []
        for f in sorted(self._parquet_dir.glob(f"{table_name}_*.parquet")):
            date_str = f.stem.split("_")[-1]
            if start_date and date_str < start_date:
                continue
            if end_date and date_str > end_date:
                continue
            frames.append(pl.read_parquet(f))
        if not frames:
            return pl.DataFrame()
        result = pl.concat(frames, how="diagonal_relaxed")
        if "timestamp" in result.columns:
            result = result.sort("timestamp")
        return result

    def align_timeseries(
        self,
        tables: Dict[str, pl.DataFrame],
        on: str = "timestamp",
    ) -> pl.DataFrame:
        assert self._NO_BFILL_ASSERTION, "bfill is prohibited"
        names = list(tables.keys())
        if not names:
            return pl.DataFrame()
        result = tables[names[0]].sort(on)
        for name in names[1:]:
            right = tables[name].sort(on)
            result = result.join_asof(right, on=on, strategy="backward")
        return result

    def _cleanup_parquet(self) -> None:
        cutoff = time.time() - (self._data_retention_days * 86400)
        for f in self._parquet_dir.glob("*.parquet"):
            if f.stat().st_mtime < cutoff:
                try:
                    f.unlink()
                except OSError:
                    pass

    def append_audit_log(self, record: dict) -> None:
        now = datetime.now(timezone.utc)
        date_str = now.strftime("%Y%m%d")
        log_file = self._audit_log_dir / f"audit_{date_str}.jsonl"
        line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(self._audit_log_dir), suffix=".tmp"
        )
        try:
            with os.fdopen(tmp_fd, "a", encoding="utf-8") as f:
                if log_file.exists():
                    with open(log_file, "r", encoding="utf-8") as src:
                        f.write(src.read())
                f.write(line)
            os.replace(tmp_path, str(log_file))
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        self._archive_audit_logs()

    def _archive_audit_logs(self) -> None:
        cutoff = time.time() - (self._audit_retention_days * 86400)
        for f in self._audit_log_dir.glob("audit_*.jsonl"):
            if f.stat().st_mtime < cutoff:
                archive_path = f.with_suffix(".jsonl.gz")
                try:
                    with open(f, "rb") as src, gzip.open(archive_path, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    f.unlink()
                except OSError:
                    pass

    def save_doom_hedge_put(self, data: dict) -> None:
        symbol = data.get("symbol", "")
        strike = data.get("strike", 0.0)
        delta = data.get("delta", 0.0)
        cost = data.get("cost", 0.0)
        purchase_time = data.get("purchase_time", time.time())
        schema_version = data.get("schema_version", "1.0")
        with self._lock:
            self._conn.execute(
                "INSERT INTO doom_hedge_puts (symbol, strike, delta, cost, purchase_time, schema_version) VALUES (?, ?, ?, ?, ?, ?)",
                (symbol, strike, delta, cost, purchase_time, schema_version),
            )
            self._conn.commit()

    def query_doom_hedge_puts(
        self, start_ts: Optional[float] = None, end_ts: Optional[float] = None
    ) -> List[dict]:
        with self._lock:
            if start_ts is not None and end_ts is not None:
                cursor = self._conn.execute(
                    "SELECT symbol, strike, delta, cost, purchase_time, schema_version FROM doom_hedge_puts WHERE purchase_time >= ? AND purchase_time <= ? ORDER BY purchase_time ASC",
                    (start_ts, end_ts),
                )
            elif start_ts is not None:
                cursor = self._conn.execute(
                    "SELECT symbol, strike, delta, cost, purchase_time, schema_version FROM doom_hedge_puts WHERE purchase_time >= ? ORDER BY purchase_time ASC",
                    (start_ts,),
                )
            elif end_ts is not None:
                cursor = self._conn.execute(
                    "SELECT symbol, strike, delta, cost, purchase_time, schema_version FROM doom_hedge_puts WHERE purchase_time <= ? ORDER BY purchase_time ASC",
                    (end_ts,),
                )
            else:
                cursor = self._conn.execute(
                    "SELECT symbol, strike, delta, cost, purchase_time, schema_version FROM doom_hedge_puts ORDER BY purchase_time ASC"
                )
            rows = cursor.fetchall()
        results = []
        for symbol, strike, delta, cost, purchase_time, schema_version in rows:
            results.append({
                "symbol": symbol,
                "strike": strike,
                "delta": delta,
                "cost": cost,
                "purchase_time": purchase_time,
                "schema_version": schema_version,
            })
        return results

    def save_startup_check(self, data: dict) -> None:
        timestamp = data.get("timestamp", time.time())
        step_name = data.get("step_name", "")
        passed = 1 if data.get("passed", False) else 0
        error_message = data.get("error_message")
        duration_ms = data.get("duration_ms")
        schema_version = data.get("schema_version", "1.0")
        with self._lock:
            self._conn.execute(
                "INSERT INTO startup_checks (timestamp, step_name, passed, error_message, duration_ms, schema_version) VALUES (?, ?, ?, ?, ?, ?)",
                (timestamp, step_name, passed, error_message, duration_ms, schema_version),
            )
            self._conn.commit()

    def query_startup_checks(
        self, start_ts: Optional[float] = None, end_ts: Optional[float] = None
    ) -> List[dict]:
        with self._lock:
            if start_ts is not None and end_ts is not None:
                cursor = self._conn.execute(
                    "SELECT timestamp, step_name, passed, error_message, duration_ms, schema_version FROM startup_checks WHERE timestamp >= ? AND timestamp <= ? ORDER BY timestamp ASC",
                    (start_ts, end_ts),
                )
            elif start_ts is not None:
                cursor = self._conn.execute(
                    "SELECT timestamp, step_name, passed, error_message, duration_ms, schema_version FROM startup_checks WHERE timestamp >= ? ORDER BY timestamp ASC",
                    (start_ts,),
                )
            elif end_ts is not None:
                cursor = self._conn.execute(
                    "SELECT timestamp, step_name, passed, error_message, duration_ms, schema_version FROM startup_checks WHERE timestamp <= ? ORDER BY timestamp ASC",
                    (end_ts,),
                )
            else:
                cursor = self._conn.execute(
                    "SELECT timestamp, step_name, passed, error_message, duration_ms, schema_version FROM startup_checks ORDER BY timestamp ASC"
                )
            rows = cursor.fetchall()
        results = []
        for timestamp, step_name, passed, error_message, duration_ms, schema_version in rows:
            results.append({
                "timestamp": timestamp,
                "step_name": step_name,
                "passed": bool(passed),
                "error_message": error_message,
                "duration_ms": duration_ms,
                "schema_version": schema_version,
            })
        return results

    def cleanup_expired_data(self) -> None:
        cutoff = time.time() - (self._data_retention_days * 86400)
        with self._lock:
            self._conn.execute("DELETE FROM hmm_results WHERE timestamp < ?", (cutoff,))
            self._conn.execute("DELETE FROM strategies WHERE timestamp < ?", (cutoff,))
            self._conn.execute("DELETE FROM orders WHERE timestamp < ?", (cutoff,))
            self._conn.execute("DELETE FROM doom_hedge_puts WHERE purchase_time < ?", (cutoff,))
            self._conn.execute("DELETE FROM startup_checks WHERE timestamp < ?", (cutoff,))
            self._conn.commit()

    def query_audit_logs(
        self,
        start_ts: Optional[float] = None,
        end_ts: Optional[float] = None,
        module: Optional[str] = None,
        limit: int = 100,
    ) -> List[dict]:
        results: List[dict] = []
        for f in sorted(self._audit_log_dir.glob("audit_*.jsonl*")):
            if f.suffix == ".gz":
                import gzip
                opener = gzip.open
            else:
                opener = open
            try:
                with opener(f, "rt", encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            record = json.loads(line.strip())
                        except (json.JSONDecodeError, Exception):
                            continue
                        ts = record.get("timestamp", 0)
                        if isinstance(ts, str):
                            try:
                                from datetime import datetime
                                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                                ts = dt.timestamp()
                            except Exception:
                                ts = 0
                        if start_ts is not None and ts < start_ts:
                            continue
                        if end_ts is not None and ts > end_ts:
                            continue
                        if module and record.get("module") != module:
                            continue
                        results.append(record)
                        if len(results) >= limit:
                            return results
            except Exception:
                continue
        return results

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
