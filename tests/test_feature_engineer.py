import numpy as np
import pytest

from src.layer2_hmm.feature_engineer import FeatureEngineer
from src.models.enums import DataQuality
from src.models.hmm_state import FeatureVector


class TestMVRVZScore:
    def test_mvrv_zscore_basic(self):
        n = 400
        rng = np.random.RandomState(42)
        market_cap = 1e12 + rng.randn(n) * 1e10
        realized_cap = np.full(n, 9e11)
        z = FeatureEngineer.compute_mvrv_zscore(market_cap, realized_cap, window=365)
        assert len(z) == n
        assert not np.any(np.isnan(z))

    def test_mvrv_zscore_zero_realized(self):
        market_cap = np.array([1e12, 1.1e12, 1.2e12])
        realized_cap = np.array([0.0, 0.0, 0.0])
        z = FeatureEngineer.compute_mvrv_zscore(market_cap, realized_cap, window=3)
        assert not np.any(np.isnan(z))

    def test_mvrv_zscore_constant_ratio(self):
        n = 100
        market_cap = np.full(n, 1e12)
        realized_cap = np.full(n, 5e11)
        z = FeatureEngineer.compute_mvrv_zscore(market_cap, realized_cap, window=50)
        assert not np.any(np.isnan(z))


class TestTreasuryYieldVelocity:
    def test_basic_velocity(self):
        yields = np.array([1.0, 1.5, 2.0, 2.5, 3.0])
        vel = FeatureEngineer.compute_treasury_yield_velocity(yields, n=1)
        assert len(vel) == len(yields)
        assert abs(vel[0]) < 1e-10
        assert abs(vel[1] - 0.5) < 1e-10
        assert abs(vel[2] - 0.5) < 1e-10

    def test_empty_series(self):
        vel = FeatureEngineer.compute_treasury_yield_velocity(np.array([]), n=1)
        assert len(vel) == 0

    def test_short_series(self):
        yields = np.array([1.0])
        vel = FeatureEngineer.compute_treasury_yield_velocity(yields, n=1)
        assert len(vel) == 1
        assert vel[0] == 0.0

    def test_velocity_n2(self):
        yields = np.array([1.0, 2.0, 3.0, 4.0])
        vel = FeatureEngineer.compute_treasury_yield_velocity(yields, n=2)
        assert abs(vel[2] - 1.0) < 1e-10


class TestStablecoinFlowVelocity:
    def test_basic_velocity(self):
        supply = np.array([100.0, 110.0, 120.0, 130.0])
        vel = FeatureEngineer.compute_stablecoin_flow_velocity(supply, n=1)
        assert len(vel) == len(supply)
        assert abs(vel[0]) < 1e-10
        assert abs(vel[1] - 10.0 / 100.0) < 1e-10

    def test_zero_supply(self):
        supply = np.array([0.0, 100.0])
        vel = FeatureEngineer.compute_stablecoin_flow_velocity(supply, n=1)
        assert not np.isnan(vel[1])

    def test_empty_series(self):
        vel = FeatureEngineer.compute_stablecoin_flow_velocity(np.array([]), n=1)
        assert len(vel) == 0


class TestBuildFeatureVector:
    def test_feature_vector_has_all_dimensions(self):
        n = 400
        rng = np.random.RandomState(42)
        market_cap = 1e12 + rng.randn(n) * 1e10
        realized_cap = np.full(n, 9e11)
        treasury_yield = np.cumsum(rng.randn(n) * 0.01) + 2.0
        stablecoin_supply = 1e10 + rng.randn(n) * 1e8
        fe = FeatureEngineer()
        fv = fe.build_feature_vector(
            market_cap, realized_cap, treasury_yield, stablecoin_supply,
            nlp_sentiment_score=0.3,
        )
        assert isinstance(fv, FeatureVector)
        assert hasattr(fv, "mvrv_zscore")
        assert hasattr(fv, "treasury_yield_velocity")
        assert hasattr(fv, "stablecoin_flow_velocity")
        assert hasattr(fv, "nlp_sentiment_score")

    def test_feature_vector_four_dimensions(self):
        n = 400
        rng = np.random.RandomState(42)
        market_cap = 1e12 + rng.randn(n) * 1e10
        realized_cap = np.full(n, 9e11)
        treasury_yield = np.cumsum(rng.randn(n) * 0.01) + 2.0
        stablecoin_supply = 1e10 + rng.randn(n) * 1e8
        fe = FeatureEngineer()
        fv = fe.build_feature_vector(
            market_cap, realized_cap, treasury_yield, stablecoin_supply,
            nlp_sentiment_score=0.5,
        )
        dims = [
            fv.mvrv_zscore,
            fv.treasury_yield_velocity,
            fv.stablecoin_flow_velocity,
            fv.nlp_sentiment_score,
        ]
        assert len(dims) == 4

    def test_feature_vector_with_expired_quality(self):
        n = 400
        rng = np.random.RandomState(42)
        market_cap = 1e12 + rng.randn(n) * 1e10
        realized_cap = np.full(n, 9e11)
        treasury_yield = np.cumsum(rng.randn(n) * 0.01) + 2.0
        stablecoin_supply = 1e10 + rng.randn(n) * 1e8
        fe = FeatureEngineer()
        fv = fe.build_feature_vector(
            market_cap, realized_cap, treasury_yield, stablecoin_supply,
            nlp_sentiment_score=0.3,
            data_qualities=[DataQuality.EXPIRED, DataQuality.NORMAL],
        )
        assert isinstance(fv, FeatureVector)