import sqlite3
import time
from typing import Any, Dict, List, Optional

from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)

_RETENTION_DAYS = 180


class MetricsStore:
    def __init__(self, db_path: str = "./data/ml_training_metrics.db"):
        self._db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS hmm_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    n_restarts INTEGER,
                    best_log_likelihood REAL,
                    converged INTEGER,
                    n_data_points INTEGER,
                    data_range_start TEXT,
                    data_range_end TEXT,
                    label_map TEXT,
                    metadata TEXT
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS rl_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    window_idx INTEGER,
                    episode_reward REAL,
                    sortino_ratio REAL,
                    death_penalty_count INTEGER,
                    max_drawdown REAL,
                    mean_reward REAL,
                    training_duration_seconds REAL,
                    metadata TEXT
                )"""
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_hmm_ts ON hmm_metrics(timestamp)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_rl_ts ON rl_metrics(timestamp)")

    def save_hmm_metrics(self, metrics: Dict[str, Any]) -> int:
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                """INSERT INTO hmm_metrics (timestamp, n_restarts, best_log_likelihood, converged, n_data_points, data_range_start, data_range_end, label_map, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    metrics.get("timestamp", time.time()),
                    metrics.get("n_restarts"),
                    metrics.get("best_log_likelihood"),
                    int(metrics.get("converged", False)),
                    metrics.get("n_data_points"),
                    metrics.get("data_range_start"),
                    metrics.get("data_range_end"),
                    str(metrics.get("label_map")),
                    str(metrics.get("metadata", "")),
                ),
            )
            return cursor.lastrowid

    def save_rl_metrics(self, metrics: Dict[str, Any]) -> int:
        with sqlite3.connect(self._db_path) as conn:
            cursor = conn.execute(
                """INSERT INTO rl_metrics (timestamp, window_idx, episode_reward, sortino_ratio, death_penalty_count, max_drawdown, mean_reward, training_duration_seconds, metadata)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    metrics.get("timestamp", time.time()),
                    metrics.get("window_idx"),
                    metrics.get("episode_reward"),
                    metrics.get("sortino_ratio"),
                    metrics.get("death_penalty_count"),
                    metrics.get("max_drawdown"),
                    metrics.get("mean_reward"),
                    metrics.get("training_duration_seconds"),
                    str(metrics.get("metadata", "")),
                ),
            )
            return cursor.lastrowid

    def query_metrics(self, table: str, start_ts: Optional[float] = None, end_ts: Optional[float] = None) -> List[Dict[str, Any]]:
        valid_tables = {"hmm_metrics", "rl_metrics"}
        if table not in valid_tables:
            raise ValueError(f"Invalid table: {table}. Must be one of {valid_tables}")
        conditions = []
        params: list = []
        if start_ts is not None:
            conditions.append("timestamp >= ?")
            params.append(start_ts)
        if end_ts is not None:
            conditions.append("timestamp <= ?")
            params.append(end_ts)
        where_clause = " AND ".join(conditions) if conditions else "1=1"
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(f"SELECT * FROM {table} WHERE {where_clause} ORDER BY timestamp", params).fetchall()
            return [dict(row) for row in rows]

    def cleanup_old_metrics(self):
        cutoff = time.time() - _RETENTION_DAYS * 86400
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("DELETE FROM hmm_metrics WHERE timestamp < ?", (cutoff,))
            conn.execute("DELETE FROM rl_metrics WHERE timestamp < ?", (cutoff,))