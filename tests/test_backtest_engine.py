import time
from unittest.mock import MagicMock

import polars as pl
import pytest

from src.layer5_evolution.backtest_engine import BacktestEngine, BacktestResult


def test_backtest_result_defaults():
    r = BacktestResult()
    assert r.equity_curve == []
    assert r.max_drawdown == 0.0
    assert r.sharpe_ratio == 0.0
    assert r.trade_log == []
    assert r.death_penalty_triggered is False
    assert r.margin_cutoff_triggered is False
    assert r.total_trades == 0
    assert r.winning_trades == 0
    assert r.losing_trades == 0


def test_backtest_engine_init():
    engine = BacktestEngine()
    assert engine.DEATH_PENALTY_DRAWDOWN == 0.08
    assert engine.MARGIN_CUTOFF_RATIO == 0.15


def test_run_empty_data():
    engine = BacktestEngine()
    result = engine.run("2025-01-01", "2025-12-31")
    assert isinstance(result, BacktestResult)
    assert result.equity_curve == []
    assert result.total_trades == 0


def test_run_with_persistence_no_data():
    persistence = MagicMock()
    persistence.load_timeseries.return_value = pl.DataFrame()
    engine = BacktestEngine(persistence=persistence)
    result = engine.run("2025-01-01", "2025-12-31")
    assert result.equity_curve == []


def test_load_and_align_join_asof():
    ts = [1000.0, 2000.0, 3000.0]
    df1 = pl.DataFrame({"timestamp": ts, "price": [100.0, 101.0, 102.0]})
    df2 = pl.DataFrame({"timestamp": ts, "volume": [1000.0, 1100.0, 1200.0]})

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df1
        if table_name == "hmm_results":
            return df2
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load
    engine = BacktestEngine(persistence=persistence)
    aligned = engine._load_and_align_data("2025-01-01", "2025-12-31")
    assert "price" in aligned.columns
    assert "volume" in aligned.columns
    assert aligned.height == 3


def test_load_and_align_no_bfill():
    ts1 = [1000.0, 2000.0, 3000.0]
    ts2 = [1500.0, 2500.0, 3500.0]
    df1 = pl.DataFrame({"timestamp": ts1, "price": [100.0, 101.0, 102.0]})
    df2 = pl.DataFrame({"timestamp": ts2, "volume": [1000.0, 1100.0, 1200.0]})

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df1
        if table_name == "hmm_results":
            return df2
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load
    engine = BacktestEngine(persistence=persistence)
    aligned = engine._load_and_align_data("2025-01-01", "2025-12-31")
    assert aligned.height == 3


def test_death_penalty_8_percent():
    ts = [float(i) for i in range(20)]
    pnl_changes = [0.0] * 5 + [-9000.0] + [0.0] * 14

    df = pl.DataFrame({
        "timestamp": ts[:len(pnl_changes)],
        "pnl_change": pnl_changes,
        "margin_ratio": [0.0] * len(pnl_changes),
    })

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load

    engine = BacktestEngine(persistence=persistence)
    result = engine.run("2025-01-01", "2025-12-31")
    assert result.death_penalty_triggered is True


def test_margin_cutoff_15_percent():
    ts = [float(i) for i in range(5)]
    df = pl.DataFrame({
        "timestamp": ts,
        "pnl_change": [0.0, 0.0, 0.0, 0.0, 0.0],
        "margin_ratio": [0.10, 0.12, 0.16, 0.10, 0.05],
    })

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load

    engine = BacktestEngine(persistence=persistence)
    result = engine.run("2025-01-01", "2025-12-31")
    assert result.margin_cutoff_triggered is True


def test_expanding_window_cv():
    n = 100
    ts = [float(1700000000 + i * 86400) for i in range(n)]
    df = pl.DataFrame({
        "timestamp": ts,
        "pnl_change": [100.0] * n,
        "margin_ratio": [0.05] * n,
    })

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load

    engine = BacktestEngine(persistence=persistence)
    results = engine.expanding_window_cv("2023-11-15", "2024-03-01", min_train_days=10, step_days=10)
    assert isinstance(results, list)
    for r in results:
        assert isinstance(r, BacktestResult)


def test_chain_simulation_l1_to_l4():
    ts = [float(i) for i in range(5)]
    df = pl.DataFrame({
        "timestamp": ts,
        "pnl_change": [100.0, -50.0, 200.0, -30.0, 150.0],
        "margin_ratio": [0.05, 0.06, 0.07, 0.08, 0.09],
    })

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load

    engine = BacktestEngine(persistence=persistence)
    result = engine.run("2025-01-01", "2025-12-31")
    assert len(result.equity_curve) > 1
    assert result.total_trades > 0


def test_sharpe_ratio_calculated():
    n = 50
    ts = [float(i) for i in range(n)]
    df = pl.DataFrame({
        "timestamp": ts,
        "pnl_change": [100.0 + i * 10.0 for i in range(n)],
        "margin_ratio": [0.05] * n,
    })

    persistence = MagicMock()

    def _load(table_name, start_date, end_date):
        if table_name == "market_data":
            return df
        return pl.DataFrame()

    persistence.load_timeseries.side_effect = _load

    engine = BacktestEngine(persistence=persistence)
    result = engine.run("2025-01-01", "2025-12-31")
    assert result.sharpe_ratio != 0.0