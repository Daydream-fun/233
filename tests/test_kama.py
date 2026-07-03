import numpy as np
import pytest

from src.layer2_hmm.feature_engineer import FeatureEngineer


class TestKAMABasic:
    def setup_method(self):
        self.fe = FeatureEngineer()

    def test_kama_constant_price(self):
        prices = np.full(20, 100.0)
        kama = self.fe.compute_kama(prices, period=10)
        valid = kama[~np.isnan(kama)]
        assert len(valid) > 0
        assert all(abs(v - 100.0) < 1e-6 for v in valid)

    def test_kama_insufficient_data(self):
        prices = np.array([100.0, 101.0, 102.0])
        kama = self.fe.compute_kama(prices, period=10)
        assert all(np.isnan(kama))

    def test_kama_nan_forward_fill(self):
        prices = np.array([100.0, np.nan, 102.0, 103.0, 104.0, 105.0,
                           106.0, 107.0, 108.0, 109.0, 110.0, 111.0])
        kama = self.fe.compute_kama(prices, period=10)
        valid = kama[~np.isnan(kama)]
        assert len(valid) > 0


class TestKAMATrendTracking:
    def setup_method(self):
        self.fe = FeatureEngineer()

    def test_strong_trend_fast_tracking(self):
        prices = np.array([100.0 + i * 5.0 for i in range(30)])
        kama = self.fe.compute_kama(prices, period=10)
        last_valid = kama[~np.isnan(kama)][-1]
        assert last_valid > prices[0]

    def test_noisy_oscillation_slow_smoothing(self):
        rng = np.random.RandomState(42)
        base = 100.0
        noise = rng.randn(50) * 0.5
        prices = base + noise
        prices[0] = base
        kama = self.fe.compute_kama(prices, period=10)
        valid = kama[~np.isnan(kama)]
        if len(valid) > 1:
            diffs = np.abs(np.diff(valid))
            assert np.max(diffs) < 2.0


class TestKAMAKnownValues:
    def setup_method(self):
        self.fe = FeatureEngineer()

    def test_kama_known_series(self):
        prices = np.array([
            100.0, 101.0, 102.0, 101.5, 103.0, 104.0, 103.5,
            105.0, 106.0, 107.0, 108.0, 109.0, 110.0,
        ])
        kama = self.fe.compute_kama(prices, period=10)
        assert not np.isnan(kama[10])
        assert not np.isnan(kama[11])
        assert not np.isnan(kama[12])
        assert kama[10] == prices[10]

    def test_kama_er_near_one_trend(self):
        prices = np.array([100.0 + i * 2.0 for i in range(20)])
        kama = self.fe.compute_kama(prices, period=10)
        last_price = prices[-1]
        last_kama = kama[~np.isnan(kama)][-1]
        assert abs(last_kama - last_price) < 5.0

    def test_kama_er_near_zero_flat(self):
        prices = np.array([100.0] * 20)
        kama = self.fe.compute_kama(prices, period=10)
        valid = kama[~np.isnan(kama)]
        assert all(abs(v - 100.0) < 1e-6 for v in valid)

    def test_kama_custom_fast_slow(self):
        prices = np.array([100.0 + i for i in range(20)])
        fast_sc = 2.0 / (2 + 1)
        slow_sc = 2.0 / (30 + 1)
        kama = self.fe.compute_kama(prices, period=10, fast_sc=fast_sc, slow_sc=slow_sc)
        valid = kama[~np.isnan(kama)]
        assert len(valid) > 0