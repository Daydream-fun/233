import math
import numpy as np
import polars as pl
import pytest
from scipy.stats import norm

from src.ml_training.models.data_models import DeribitOptionTick, IVResult, DataQuality
from src.ml_training.models.rl_models import AVVEnvConfig, WalkForwardWindow


@pytest.fixture
def known_bs_params():
    return {
        "S": 100.0, "K": 100.0, "T": 1.0, "r": 0.05, "sigma": 0.2,
    }


@pytest.fixture
def known_bs_prices(known_bs_params):
    p = known_bs_params
    d1 = (math.log(p["S"]/p["K"]) + (p["r"] + 0.5*p["sigma"]**2)*p["T"]) / (p["sigma"]*math.sqrt(p["T"]))
    d2 = d1 - p["sigma"]*math.sqrt(p["T"])
    call = p["S"]*norm.cdf(d1) - p["K"]*math.exp(-p["r"]*p["T"])*norm.cdf(d2)
    put = p["K"]*math.exp(-p["r"]*p["T"])*norm.cdf(-d2) - p["S"]*norm.cdf(-d1)
    return {"call": call, "put": put}


@pytest.fixture
def synthetic_option_ticks():
    ticks = []
    base_ts = 1700000000.0
    S = 100.0
    for day in range(60):
        for strike in [95, 100, 105]:
            for otype in ["call", "put"]:
                T = 30.0 / 365.0
                r = 0.05
                sigma = 0.3
                d1 = (math.log(S/strike) + (r + 0.5*sigma**2)*T) / (sigma*math.sqrt(T))
                d2 = d1 - sigma*math.sqrt(T)
                if otype == "call":
                    price = S*norm.cdf(d1) - strike*math.exp(-r*T)*norm.cdf(d2)
                else:
                    price = strike*math.exp(-r*T)*norm.cdf(-d2) - S*norm.cdf(-d1)
                bid = price * 0.99
                ask = price * 1.01
                ticks.append({
                    "timestamp": base_ts + day * 86400,
                    "instrument_name": f"BTC-{day+1:02d}-{strike}-{otype[0].upper()}",
                    "underlying_price": S,
                    "strike": strike,
                    "option_type": otype,
                    "expiry_ts": base_ts + (day + 30) * 86400,
                    "mark_price": price,
                    "best_bid": bid,
                    "best_ask": ask,
                    "open_interest": 1000.0,
                    "dte": 30,
                    "date": f"2023-{(day//30)+1:02d}-{(day%30)+1:02d}",
                })
    return pl.DataFrame(ticks)


@pytest.fixture
def extreme_feature_data():
    np.random.seed(42)
    n = 500
    panic = np.column_stack([np.random.normal(80, 5, n//4), np.random.normal(-2.0, 0.3, n//4)])
    bull = np.column_stack([np.random.normal(40, 3, n//4), np.random.normal(1.5, 0.3, n//4)])
    chop = np.column_stack([np.random.normal(50, 4, n//4), np.random.normal(0.0, 0.2, n//4)])
    bubble = np.column_stack([np.random.normal(75, 5, n//4), np.random.normal(2.5, 0.3, n//4)])
    data = np.vstack([panic, bull, chop, bubble])
    np.random.shuffle(data)
    return data


@pytest.fixture
def misaligned_time_series():
    dates_high = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    dates_low = ["2024-01-01", "2024-01-03", "2024-01-05"]
    high_freq = pl.DataFrame({
        "date": dates_high,
        "atm_iv_30d": [60.0, 62.0, 58.0, 65.0, 63.0],
    })
    low_freq = pl.DataFrame({
        "date": dates_low,
        "dgs10": [4.0, 4.2, 4.1],
    })
    return high_freq, low_freq


@pytest.fixture
def avv_env_config():
    return AVVEnvConfig(
        window_size=10,
        death_penalty_threshold=0.08,
        death_penalty_reward=-100.0,
        max_margin_ratio=0.15,
        taker_fee_multiplier=2.0,
        initial_capital=100000.0,
    )