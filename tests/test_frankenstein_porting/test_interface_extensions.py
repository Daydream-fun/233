import numpy as np
import pytest

from src.models.market_data import OrderBookDelta, OrderBookLevel
from src.ml_training.models.hmm_models import HMMModelArtifact, RestartResult, LabelSwitchingReport
from src.ml_training.models.rl_models import WalkForwardWindow, PurgedKFoldConfig, ValidationMode
from src.infrastructure.redis_bus import RedisStateBus


class TestOrderBookDelta:
    def test_frozen(self):
        delta = OrderBookDelta(symbol="BTC-USD", exchange_timestamp=1000.0, local_timestamp=1001.0)
        with pytest.raises(AttributeError):
            delta.symbol = "ETH-USD"

    def test_default_values(self):
        delta = OrderBookDelta()
        assert delta.symbol == ""
        assert delta.exchange_timestamp == 0.0
        assert delta.local_timestamp == 0.0
        assert delta.bids_delta == ()
        assert delta.asks_delta == ()
        assert delta.is_snapshot is False
        assert delta.sequence == 0

    def test_with_levels(self):
        bids = (OrderBookLevel(price=50000.0, size=1.5),)
        asks = (OrderBookLevel(price=50100.0, size=2.0),)
        delta = OrderBookDelta(
            symbol="BTC-USD",
            exchange_timestamp=1000.0,
            local_timestamp=1001.0,
            bids_delta=bids,
            asks_delta=asks,
            is_snapshot=True,
            sequence=42,
        )
        assert len(delta.bids_delta) == 1
        assert delta.bids_delta[0].price == 50000.0
        assert delta.is_snapshot is True
        assert delta.sequence == 42

    def test_negative_sequence_clamped(self):
        delta = OrderBookDelta(sequence=-5)
        assert delta.sequence == 0

    def test_timestamp_clamped(self):
        delta = OrderBookDelta(exchange_timestamp=-1.0)
        assert delta.exchange_timestamp == 0.0


class TestRedisObPrefix:
    def test_ob_prefix_in_valid_prefixes(self):
        from src.infrastructure.redis_bus import VALID_PREFIXES
        assert "ob:" in VALID_PREFIXES

    def test_publish_batch_in_memory(self):
        from src.infrastructure.redis_bus import _InMemoryFallback
        fallback = _InMemoryFallback()
        received = []
        fallback.subscribe("ob:BTC-USD", lambda msg: received.append(msg))
        fallback.publish_batch("ob:BTC-USD", [{"seq": i} for i in range(5)])
        assert len(received) == 5


class TestHMMModelArtifactConfidence:
    def test_label_confidence_field(self):
        artifact = HMMModelArtifact(label_confidence={0: 0.95, 1: 0.88})
        assert artifact.label_confidence[0] == 0.95
        assert artifact.label_confidence[1] == 0.88

    def test_backward_compatible(self):
        artifact = HMMModelArtifact()
        assert artifact.label_confidence == {}


class TestRestartResult:
    def test_frozen(self):
        r = RestartResult(seed=42, converged=True, log_likelihood=-100.0)
        with pytest.raises(AttributeError):
            r.seed = 99

    def test_defaults(self):
        r = RestartResult()
        assert r.seed == 0
        assert r.converged is False
        assert r.log_likelihood == -np.inf
        assert r.model_params is None
        assert r.label_map is None


class TestLabelSwitchingReport:
    def test_frozen(self):
        report = LabelSwitchingReport(n_restarts=20, n_converged=15)
        with pytest.raises(AttributeError):
            report.n_restarts = 10

    def test_defaults(self):
        report = LabelSwitchingReport()
        assert report.n_restarts == 0
        assert report.label_consistency_score == 0.0
        assert report.detected_switches == ()
        assert report.all_log_likelihoods == ()


class TestWalkForwardWindowEmbargo:
    def test_embargo_days_field(self):
        w = WalkForwardWindow(
            train_start="2020-01-01", train_end="2020-06-01",
            val_start="2020-06-06", val_end="2020-07-01",
            embargo_days=5,
        )
        assert w.embargo_days == 5

    def test_backward_compatible(self):
        w = WalkForwardWindow(
            train_start="2020-01-01", train_end="2020-06-01",
            val_start="2020-06-01", val_end="2020-07-01",
        )
        assert w.embargo_days == 0


class TestPurgedKFoldConfig:
    def test_defaults(self):
        config = PurgedKFoldConfig()
        assert config.n_splits == 5
        assert config.embargo_days == 5
        assert config.min_train_days == 180


class TestValidationMode:
    def test_values(self):
        assert ValidationMode.ROLLING == "rolling"
        assert ValidationMode.EXPANDING == "expanding"
        assert ValidationMode.PURGED_KFOLD == "purged_kfold"

    def test_from_string(self):
        assert ValidationMode("rolling") == ValidationMode.ROLLING


class TestBSNewMethods:
    def test_vanna_returns_float(self):
        from src.layer3_strategy.bs_pricer import BlackScholesPricer
        result = BlackScholesPricer.vanna(100, 105, 1, 0.05, 0.2)
        assert isinstance(result, float)

    def test_charm_returns_float(self):
        from src.layer3_strategy.bs_pricer import BlackScholesPricer
        result = BlackScholesPricer.charm(100, 105, 1, 0.05, 0.2)
        assert isinstance(result, float)

    def test_vomma_returns_float(self):
        from src.layer3_strategy.bs_pricer import BlackScholesPricer
        result = BlackScholesPricer.vomma(100, 105, 1, 0.05, 0.2)
        assert isinstance(result, float)

    def test_greeks_vectorized_returns_dict(self):
        from src.layer3_strategy.bs_pricer import BlackScholesPricer
        result = BlackScholesPricer.greeks_vectorized(
            np.array([100.0]), np.array([105.0]),
            np.array([1.0]), np.array([0.05]),
            np.array([0.2]),
        )
        assert "delta" in result
        assert "vanna" in result

    def test_implied_volatility_jaeckel_returns_float(self):
        from src.layer3_strategy.bs_pricer import BlackScholesPricer
        price = BlackScholesPricer.price(100, 105, 1, 0.05, 0.2)
        result = BlackScholesPricer.implied_volatility_jaeckel(100, 105, 1, 0.05, price)
        assert isinstance(result, float)