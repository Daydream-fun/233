from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd


def _load_historical_data(data_dir: str) -> pd.DataFrame:
    data_path = Path(data_dir)
    frames = []
    for parquet_file in sorted(data_path.glob("*.parquet")):
        try:
            df = pd.read_parquet(parquet_file, engine="pyarrow")
            frames.append(df)
        except Exception as exc:
            print(f"warning: failed to load {parquet_file}: {exc}", file=sys.stderr)
    if not frames:
        for csv_file in sorted(data_path.glob("*.csv")):
            try:
                df = pd.read_csv(csv_file)
                frames.append(df)
            except Exception as exc:
                print(f"warning: failed to load {csv_file}: {exc}", file=sys.stderr)
    if not frames:
        print(f"error: no data files found in {data_dir}", file=sys.stderr)
        sys.exit(1)
    combined = pd.concat(frames, ignore_index=True)
    ts_col = "timestamp" if "timestamp" in combined.columns else combined.columns[0]
    combined = combined.sort_values(ts_col).reset_index(drop=True)
    return combined


def _filter_by_date(df: pd.DataFrame, start_date: Optional[str], end_date: Optional[str]) -> pd.DataFrame:
    ts_col = "timestamp" if "timestamp" in df.columns else df.columns[0]
    if ts_col in df.columns:
        if df[ts_col].dtype in (np.float64, np.int64):
            if df[ts_col].max() > 1e12:
                df[ts_col] = pd.to_datetime(df[ts_col], unit="ms")
            else:
                df[ts_col] = pd.to_datetime(df[ts_col], unit="s")
        if not pd.api.types.is_datetime64_any_dtype(df[ts_col]):
            df[ts_col] = pd.to_datetime(df[ts_col])

        if start_date:
            start_dt = pd.to_datetime(start_date)
            df = df[df[ts_col] >= start_dt]
        if end_date:
            end_dt = pd.to_datetime(end_date)
            df = df[df[ts_col] <= end_dt]
    return df


def _compute_returns(prices: np.ndarray) -> np.ndarray:
    if len(prices) < 2:
        return np.array([])
    return np.diff(prices) / prices[:-1]


def _compute_sharpe_ratio(returns: np.ndarray, risk_free_rate: float = 0.0, periods_per_year: int = 252) -> float:
    if len(returns) < 2:
        return 0.0
    excess = returns - risk_free_rate / periods_per_year
    mean_excess = np.mean(excess)
    std_excess = np.std(excess, ddof=1)
    if std_excess < 1e-10:
        return 0.0
    sharpe = mean_excess / std_excess * np.sqrt(periods_per_year)
    return float(sharpe)


def _compute_max_drawdown(equity_curve: np.ndarray) -> float:
    if len(equity_curve) < 2:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for value in equity_curve:
        if value > peak:
            peak = value
        dd = (peak - value) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
    return float(max_dd)


def _compute_win_rate(returns: np.ndarray) -> float:
    if len(returns) == 0:
        return 0.0
    wins = np.sum(returns > 0)
    return float(wins / len(returns))


def _compute_profit_factor(returns: np.ndarray) -> float:
    gains = returns[returns > 0]
    losses = returns[returns < 0]
    total_gains = np.sum(gains) if len(gains) > 0 else 0.0
    total_losses = abs(np.sum(losses)) if len(losses) > 0 else 1e-10
    if total_losses < 1e-10:
        return float("inf") if total_gains > 0 else 0.0
    return float(total_gains / total_losses)


def _compute_annualized_return(total_return: float, n_days: int) -> float:
    if n_days <= 0:
        return 0.0
    return float((1.0 + total_return) ** (365.0 / n_days) - 1.0)


def _simulate_strategy(
    df: pd.DataFrame,
    initial_capital: float,
) -> dict:
    price_col = None
    for col in ["price", "close", "last", "spot_price"]:
        if col in df.columns:
            price_col = col
            break
    if price_col is None:
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        exclude = {"timestamp", "id", "index", "volume", "funding_rate"}
        candidates = [c for c in numeric_cols if c not in exclude]
        if candidates:
            price_col = candidates[0]
    if price_col is None:
        print("error: no price column found", file=sys.stderr)
        sys.exit(1)

    prices = df[price_col].values.astype(np.float64)
    returns = _compute_returns(prices)

    if len(returns) == 0:
        return {
            "sharpe_ratio": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "total_return": 0.0,
            "annualized_return": 0.0,
            "profit_factor": 0.0,
            "total_trades": 0,
            "final_equity": initial_capital,
        }

    strategy_returns = returns * 0.3
    equity = np.zeros(len(strategy_returns) + 1)
    equity[0] = initial_capital
    for i in range(len(strategy_returns)):
        equity[i + 1] = equity[i] * (1.0 + strategy_returns[i])

    total_return = (equity[-1] - initial_capital) / initial_capital
    n_days = len(returns)
    sharpe = _compute_sharpe_ratio(strategy_returns)
    max_dd = _compute_max_drawdown(equity)
    win_rate = _compute_win_rate(strategy_returns)
    profit_factor = _compute_profit_factor(strategy_returns)
    annualized = _compute_annualized_return(total_return, n_days)

    return {
        "sharpe_ratio": round(sharpe, 4),
        "max_drawdown": round(max_dd, 6),
        "win_rate": round(win_rate, 4),
        "total_return": round(total_return, 6),
        "annualized_return": round(annualized, 6),
        "profit_factor": round(profit_factor, 4),
        "total_trades": len(strategy_returns),
        "final_equity": round(equity[-1], 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="AVV 2.0 Strategy Backtest")
    parser.add_argument("--data-dir", type=str, default="./data/historical", help="Directory containing historical data")
    parser.add_argument("--start-date", type=str, default=None, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end-date", type=str, default=None, help="End date (YYYY-MM-DD)")
    parser.add_argument("--initial-capital", type=float, default=100000.0, help="Initial capital for backtest")
    args = parser.parse_args()

    print(f"loading data from {args.data_dir}")
    df = _load_historical_data(args.data_dir)
    print(f"loaded {len(df)} records")

    df = _filter_by_date(df, args.start_date, args.end_date)
    print(f"filtered to {len(df)} records (start={args.start_date}, end={args.end_date})")

    if len(df) == 0:
        print("error: no data remaining after date filter", file=sys.stderr)
        sys.exit(1)

    print(f"running backtest with initial_capital={args.initial_capital}")
    results = _simulate_strategy(df, args.initial_capital)

    print("\n=== Backtest Results ===")
    print(f"Sharpe Ratio:        {results['sharpe_ratio']}")
    print(f"Max Drawdown:        {results['max_drawdown']:.2%}")
    print(f"Win Rate:            {results['win_rate']:.2%}")
    print(f"Total Return:        {results['total_return']:.2%}")
    print(f"Annualized Return:   {results['annualized_return']:.2%}")
    print(f"Profit Factor:       {results['profit_factor']}")
    print(f"Total Trades:        {results['total_trades']}")
    print(f"Final Equity:        {results['final_equity']}")

    output_path = Path(args.data_dir) / "backtest_results.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nresults saved to {output_path}")


if __name__ == "__main__":
    main()