import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

import polars as pl

from src.infrastructure.metrics import registry as metrics_registry


@dataclass
class BacktestResult:
    equity_curve: List[float] = field(default_factory=list)
    max_drawdown: float = 0.0
    sharpe_ratio: float = 0.0
    trade_log: List[Dict[str, Any]] = field(default_factory=list)
    death_penalty_triggered: bool = False
    margin_cutoff_triggered: bool = False
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0


class BacktestEngine:
    DEATH_PENALTY_DRAWDOWN = 0.08
    MARGIN_CUTOFF_RATIO = 0.15

    def __init__(self, persistence=None, dry_run_exchange=None) -> None:
        self._persistence = persistence
        self._dry_run_exchange = dry_run_exchange

    def _load_and_align_data(self, start_date: str, end_date: str) -> pl.DataFrame:
        if self._persistence is None:
            return pl.DataFrame()

        tables = {}
        for table_name in ["market_data", "hmm_results", "option_data"]:
            try:
                df = self._persistence.load_timeseries(table_name, start_date=start_date, end_date=end_date)
                if df.height > 0:
                    tables[table_name] = df
            except Exception:
                continue

        if not tables:
            return pl.DataFrame()

        aligned = None
        for name, df in tables.items():
            if aligned is None:
                aligned = df
            else:
                if "timestamp" in aligned.columns and "timestamp" in df.columns:
                    aligned = aligned.join_asof(
                        df.sort("timestamp"),
                        on="timestamp",
                    )

        assert aligned is not None
        return aligned

    def run(self, start_date: str, end_date: str) -> BacktestResult:
        data = self._load_and_align_data(start_date, end_date)
        if data.height == 0:
            return BacktestResult()

        result = BacktestResult()
        equity = 100000.0
        peak_equity = equity
        equity_curve = [equity]
        trade_log = []

        for i in range(data.height):
            row = data.row(i, named=True)

            drawdown = (peak_equity - equity) / peak_equity if peak_equity > 0 else 0.0

            if drawdown >= self.DEATH_PENALTY_DRAWDOWN:
                result.death_penalty_triggered = True
                metrics_registry.inc_counter("avv_backtest_death_penalty")
                break

            margin_ratio = row.get("margin_ratio", 0.0)
            if isinstance(margin_ratio, (int, float)) and margin_ratio >= self.MARGIN_CUTOFF_RATIO:
                result.margin_cutoff_triggered = True
                metrics_registry.inc_counter("avv_backtest_margin_cutoff")
                equity *= 0.85

            pnl_change = row.get("pnl_change", 0.0)
            if isinstance(pnl_change, (int, float)):
                equity += pnl_change

            if equity > peak_equity:
                peak_equity = equity

            equity_curve.append(equity)

            trade_log.append({
                "timestamp": row.get("timestamp", 0.0),
                "equity": equity,
                "drawdown": drawdown,
                "margin_ratio": margin_ratio,
            })

        result.equity_curve = equity_curve
        result.trade_log = trade_log
        result.total_trades = len(trade_log)

        if peak_equity > 0:
            result.max_drawdown = (peak_equity - min(equity_curve)) / peak_equity

        returns = []
        for j in range(1, len(equity_curve)):
            if equity_curve[j - 1] > 0:
                returns.append((equity_curve[j] - equity_curve[j - 1]) / equity_curve[j - 1])

        if returns:
            avg_ret = sum(returns) / len(returns)
            std_ret = (sum((r - avg_ret) ** 2 for r in returns) / len(returns)) ** 0.5
            result.sharpe_ratio = (avg_ret / std_ret * (252 ** 0.5)) if std_ret > 0 else 0.0

        return result

    def expanding_window_cv(self, start_date: str, end_date: str, min_train_days: int = 30, step_days: int = 30) -> List[BacktestResult]:
        results = []
        start_ts = datetime.strptime(start_date, "%Y-%m-%d").timestamp()
        end_ts = datetime.strptime(end_date, "%Y-%m-%d").timestamp()

        train_start = start_ts
        while train_start + min_train_days * 86400 < end_ts:
            train_end = train_start + min_train_days * 86400
            test_end = min(train_end + step_days * 86400, end_ts)

            train_start_str = datetime.fromtimestamp(train_start).strftime("%Y-%m-%d")
            test_end_str = datetime.fromtimestamp(test_end).strftime("%Y-%m-%d")

            bt_result = self.run(train_start_str, test_end_str)
            results.append(bt_result)

            train_start = train_end

        return results