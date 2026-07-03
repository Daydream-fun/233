import json
import sqlite3
import time
from multiprocessing import Process
from pathlib import Path
from typing import Optional

import structlog

from src.models.enums import OrderSide
from src.models.position_order import PositionData

logger = structlog.get_logger(__name__)

_SHARED_DB_PATH = "./data/theta_gamma_shared.db"


class _SharedStorage:

    def __init__(self, db_path: str = _SHARED_DB_PATH) -> None:
        self._db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db(db_path)

    @staticmethod
    def _init_db(db_path: str) -> None:
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS daemon_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                command_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                processed INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS daemon_status (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_check_timestamp REAL NOT NULL,
                risk_control TEXT NOT NULL DEFAULT 'healthy',
                active_positions TEXT DEFAULT '[]',
                roll_retry_count INTEGER DEFAULT 0,
                last_roll_attempt REAL DEFAULT 0.0
            );
            CREATE INDEX IF NOT EXISTS idx_commands_processed ON daemon_commands(processed);
        """)
        conn.commit()
        conn.execute("""
            INSERT OR IGNORE INTO daemon_status (id, last_check_timestamp, risk_control)
            VALUES (1, 0.0, 'healthy')
        """)
        conn.commit()
        conn.close()

    def push_command(self, command_type: str, payload: dict) -> None:
        conn = sqlite3.connect(self._db_path)
        conn.execute(
            "INSERT INTO daemon_commands (timestamp, command_type, payload) VALUES (?, ?, ?)",
            (time.time(), command_type, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()
        conn.close()

    def fetch_unprocessed_commands(self) -> list:
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "SELECT id, command_type, payload FROM daemon_commands WHERE processed = 0 ORDER BY timestamp ASC"
        )
        rows = cursor.fetchall()
        results = []
        for row in rows:
            results.append({"id": row[0], "command_type": row[1], "payload": json.loads(row[2])})
        if results:
            ids = [r["id"] for r in results]
            placeholders = ",".join("?" * len(ids))
            conn.execute(f"UPDATE daemon_commands SET processed = 1 WHERE id IN ({placeholders})", ids)
            conn.commit()
        conn.close()
        return results

    def update_status(
        self,
        risk_control: str = "healthy",
        roll_retry_count: int = 0,
        active_positions: Optional[list] = None,
    ) -> None:
        conn = sqlite3.connect(self._db_path)
        positions_json = json.dumps(active_positions or [], ensure_ascii=False)
        conn.execute("""
            UPDATE daemon_status
            SET last_check_timestamp = ?,
                risk_control = ?,
                roll_retry_count = ?,
                active_positions = ?
            WHERE id = 1
        """, (time.time(), risk_control, roll_retry_count, positions_json))
        conn.commit()
        conn.close()

    def get_status(self) -> dict:
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "SELECT last_check_timestamp, risk_control, roll_retry_count, active_positions FROM daemon_status WHERE id = 1"
        )
        row = cursor.fetchone()
        conn.close()
        if row is None:
            return {"last_check_timestamp": 0.0, "risk_control": "down", "roll_retry_count": 0, "active_positions": []}
        return {
            "last_check_timestamp": row[0],
            "risk_control": row[1],
            "roll_retry_count": row[2],
            "active_positions": json.loads(row[3]) if row[3] else [],
        }


def _daemon_main(
    db_path: str,
    check_interval_seconds: int,
    profit_take_threshold: float,
    force_roll_dte: int,
    roll_retry_interval_minutes: int,
    roll_max_retries: int,
) -> None:
    import structlog as _structlog
    _logger = _structlog.get_logger("theta_gamma_daemon")
    storage = _SharedStorage(db_path)
    _logger.info("theta_gamma_daemon.started", check_interval=check_interval_seconds)

    while True:
        try:
            status = storage.get_status()
            commands = storage.fetch_unprocessed_commands()

            for cmd in commands:
                cmd_type = cmd["command_type"]
                payload = cmd["payload"]
                _logger.info("theta_gamma_daemon.command", command_type=cmd_type, payload=payload)

                if cmd_type == "update_positions":
                    storage.update_status(
                        risk_control=status.get("risk_control", "healthy"),
                        roll_retry_count=status.get("roll_retry_count", 0),
                        active_positions=payload.get("positions", []),
                    )
                    status = storage.get_status()

                elif cmd_type == "profit_take_triggered":
                    _logger.info(
                        "theta_gamma_daemon.profit_take_executing",
                        position=payload,
                    )
                    storage.push_command("doom_hedge_allocation", {
                        "profit_premium": payload.get("profit_premium", 0.0),
                        "source": "profit_take",
                    })

                elif cmd_type == "force_roll":
                    _logger.warning(
                        "theta_gamma_daemon.force_roll_executing",
                        position=payload,
                    )

            active_positions = status.get("active_positions", [])
            roll_retry_count = status.get("roll_retry_count", 0)
            current_risk = status.get("risk_control", "healthy")

            for pos_data in active_positions:
                symbol = pos_data.get("symbol", "")
                entry_price = pos_data.get("entry_price", 0.0)
                current_price = pos_data.get("current_price", 0.0)
                dte = pos_data.get("dte", 0.0)
                unrealized_pnl = pos_data.get("unrealized_pnl", 0.0)
                side_value = pos_data.get("side", "buy")
                premium_paid = pos_data.get("premium", entry_price)

                if premium_paid > 0.0:
                    pnl_ratio = unrealized_pnl / premium_paid
                else:
                    pnl_ratio = 0.0

                if pnl_ratio >= profit_take_threshold:
                    _logger.info(
                        "theta_gamma_daemon.profit_take",
                        symbol=symbol,
                        pnl_ratio=round(pnl_ratio, 4),
                        threshold=profit_take_threshold,
                    )
                    storage.push_command("profit_take_triggered", {
                        "symbol": symbol,
                        "side": side_value,
                        "unrealized_pnl": unrealized_pnl,
                        "profit_premium": unrealized_pnl,
                    })

                if dte <= force_roll_dte and dte >= 0:
                    _logger.warning(
                        "theta_gamma_daemon.roll_required",
                        symbol=symbol,
                        dte=dte,
                        force_roll_dte=force_roll_dte,
                    )
                    if roll_retry_count < roll_max_retries:
                        last_attempt = status.get("last_roll_attempt", 0.0)
                        if time.time() - last_attempt >= roll_retry_interval_minutes * 60:
                            storage.push_command("force_roll", {
                                "symbol": symbol,
                                "dte": dte,
                            })
                            storage.update_status(
                                risk_control=current_risk,
                                roll_retry_count=roll_retry_count + 1,
                                active_positions=active_positions,
                            )
                            _logger.info(
                                "theta_gamma_daemon.roll_attempt",
                                attempt=roll_retry_count + 1,
                                max_retries=roll_max_retries,
                            )
                    else:
                        storage.update_status(
                            risk_control="critical",
                            roll_retry_count=roll_retry_count,
                            active_positions=active_positions,
                        )
                        _logger.critical(
                            "theta_gamma_daemon.roll_failed_max_retries",
                            symbol=symbol,
                            attempts=roll_retry_count,
                        )

            storage.update_status(
                risk_control=status.get("risk_control", "healthy") if roll_retry_count < roll_max_retries else "critical",
                roll_retry_count=roll_retry_count,
                active_positions=active_positions,
            )

        except Exception as exc:
            _logger.error("theta_gamma_daemon.check_error", error=str(exc))

        time.sleep(check_interval_seconds)


class ThetaGammaCutDaemon:

    def __init__(
        self,
        db_path: str = _SHARED_DB_PATH,
        check_interval_seconds: int = 30,
        profit_take_threshold: float = 0.50,
        force_roll_dte: int = 21,
        roll_retry_interval_minutes: int = 5,
        roll_max_retries: int = 12,
    ) -> None:
        self._db_path = db_path
        self._check_interval_seconds = check_interval_seconds
        self._profit_take_threshold = profit_take_threshold
        self._force_roll_dte = force_roll_dte
        self._roll_retry_interval_minutes = roll_retry_interval_minutes
        self._roll_max_retries = roll_max_retries
        self._storage = _SharedStorage(db_path)
        self._process: Optional[Process] = None

    def start(self) -> None:
        if self._process is not None and self._process.is_alive():
            logger.warning("theta_gamma_daemon.already_running")
            return
        self._process = Process(
            target=_daemon_main,
            args=(
                self._db_path,
                self._check_interval_seconds,
                self._profit_take_threshold,
                self._force_roll_dte,
                self._roll_retry_interval_minutes,
                self._roll_max_retries,
            ),
            daemon=True,
        )
        self._process.start()
        logger.info("theta_gamma_daemon.process_started", pid=self._process.pid)

    def stop(self) -> None:
        if self._process is not None and self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=10.0)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(timeout=5.0)
            logger.info("theta_gamma_daemon.process_stopped")

    def update_positions(self, positions: list) -> None:
        self._storage.push_command("update_positions", {"positions": positions})

    def get_status(self) -> dict:
        return self._storage.get_status()

    def get_risk_control_status(self) -> str:
        return self._storage.get_status().get("risk_control", "down")

    @property
    def is_alive(self) -> bool:
        return self._process is not None and self._process.is_alive()