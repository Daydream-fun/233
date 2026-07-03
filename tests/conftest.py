import sys
import os
import time
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import numpy as np
import pytest

from src.models.enums import (
    DataQuality,
    ExecutionMode,
    OrderSide,
    Regime,
    StrategyType,
)
from src.models.hmm_state import FeatureVector, ProbMatrix
from src.models.market_data import (
    OptionChainData,
    OptionQuote,
    OrderBookData,
    OrderBookLevel,
)
from src.models.position_order import OrderResult
from src.models.risk_control import OBIMetrics
from src.models.strategy_execution import OptionLeg


@pytest.fixture
def redis_mock():
    with patch("redis.Redis") as mock_cls:
        instance = MagicMock()
        instance.get.return_value = None
        instance.set.return_value = True
        instance.publish.return_value = 1
        instance.ping.return_value = True
        mock_cls.return_value = instance
        yield instance


@pytest.fixture
def okx_api_mock():
    api = MagicMock()
    api.get_orderbook = AsyncMock()
    api.get_option_chain = AsyncMock()
    api.get_dvol = AsyncMock(return_value=55.0)
    api.submit_limit_order = AsyncMock()
    api.amend_order = AsyncMock()
    api.cancel_order = AsyncMock()
    api.get_positions = AsyncMock(return_value=[])
    api.get_account_balance = AsyncMock()
    return api


@pytest.fixture
def sample_market_data_point():
    from src.models.market_data import MarketDataPoint

    return MarketDataPoint(
        schema_version="1.0",
        timestamp=time.time(),
        symbol="BTC-USDT",
        price=50000.0,
        volume=1000.0,
        bid=49999.0,
        ask=50001.0,
        funding_rate=0.0001,
        data_quality=DataQuality.NORMAL,
    )


@pytest.fixture
def sample_orderbook():
    bids = tuple(
        OrderBookLevel(price=50000.0 - i * 0.5, size=10.0 + i * 2.0)
        for i in range(10)
    )
    asks = tuple(
        OrderBookLevel(price=50001.0 + i * 0.5, size=8.0 + i * 1.5)
        for i in range(10)
    )
    return OrderBookData(
        schema_version="1.0",
        timestamp=time.time(),
        symbol="BTC-USD",
        bids=bids,
        asks=asks,
    )


@pytest.fixture
def sample_option_chain():
    quotes = []
    for i, strike in enumerate([95000, 97000, 100000, 103000, 105000]):
        q = OptionQuote(
            schema_version="1.0",
            symbol=f"BTC-USD-{strike}-P",
            strike=float(strike),
            expiry=time.time() + 30 * 86400,
            option_type="put",
            bid=0.5 + i * 0.1,
            ask=0.6 + i * 0.1,
            implied_vol=0.6 + i * 0.02,
            delta=-(0.05 + i * 0.05),
            gamma=0.001 + i * 0.0005,
            theta=-0.01 - i * 0.005,
            vega=10.0 + i * 2.0,
            open_interest=500.0 + i * 100.0,
            volume=100.0 + i * 20.0,
        )
        quotes.append(q)
    for i, strike in enumerate([95000, 97000, 100000, 103000, 105000]):
        q = OptionQuote(
            schema_version="1.0",
            symbol=f"BTC-USD-{strike}-C",
            strike=float(strike),
            expiry=time.time() + 30 * 86400,
            option_type="call",
            bid=0.6 + i * 0.1,
            ask=0.7 + i * 0.1,
            implied_vol=0.55 + i * 0.02,
            delta=0.05 + i * 0.05,
            gamma=0.001 + i * 0.0005,
            theta=-0.008 - i * 0.005,
            vega=10.0 + i * 2.0,
            open_interest=400.0 + i * 100.0,
            volume=80.0 + i * 20.0,
        )
        quotes.append(q)
    return OptionChainData(
        schema_version="1.0",
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=tuple(quotes),
    )


@pytest.fixture
def sample_hmm_observations():
    rng = np.random.RandomState(42)
    n_samples = 500
    n_features = 4
    means = np.array([[0.0, 0.0, 0.0, 0.0],
                       [1.0, 0.5, 0.3, 0.2],
                       [-0.5, 0.2, 0.1, -0.1],
                       [0.8, -0.3, 0.4, 0.5]])
    cov = np.eye(n_features) * 0.1
    data = []
    for _ in range(n_samples):
        state = rng.randint(0, 4)
        sample = rng.multivariate_normal(means[state], cov)
        data.append(sample)
    return np.array(data)


@pytest.fixture
def sample_feature_vector():
    return FeatureVector(
        mvrv_zscore=1.5,
        treasury_yield_velocity=0.02,
        stablecoin_flow_velocity=0.01,
        nlp_sentiment_score=0.3,
    )


@pytest.fixture
def sample_prob_matrix():
    return ProbMatrix(
        p_panic=0.1,
        p_bull_trend=0.4,
        p_chop=0.3,
        p_bubble=0.2,
    )


@pytest.fixture
def sample_candidate_structure():
    from src.layer3_strategy.option_assembler import CandidateStructure

    short_leg = OptionLeg(
        symbol="BTC-USD-100000-P",
        option_type="put",
        side=OrderSide.SELL,
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        quantity=1.0,
        delta=-0.15,
        premium=2.5,
    )
    long_leg = OptionLeg(
        symbol="BTC-USD-95000-P",
        option_type="put",
        side=OrderSide.BUY,
        strike=95000.0,
        expiry=time.time() + 30 * 86400,
        quantity=1.0,
        delta=-0.05,
        premium=1.0,
    )
    return CandidateStructure(
        strategy_type=StrategyType.VERTICAL_SPREAD,
        legs=(short_leg, long_leg),
        net_delta=-0.10,
        net_gamma=0.0,
        net_theta=0.0,
        net_vega=0.0,
        theoretical_pnl_ratio=2.0,
        max_loss=5000.0,
        liquidity_score=0.95,
        skew_efficiency=0.8,
        composite_score=0.75,
    )