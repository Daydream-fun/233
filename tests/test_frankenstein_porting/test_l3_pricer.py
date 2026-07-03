import math

import numpy as np
import pytest
from scipy.stats import norm

from src.layer3_strategy.bs_pricer import BlackScholesPricer


class TestVectorizedGreeks:
    def test_array_length_matches(self):
        n = 10
        S = np.full(n, 100.0)
        K = np.full(n, 105.0)
        T = np.full(n, 1.0)
        r = np.full(n, 0.05)
        sigma = np.full(n, 0.2)
        result = BlackScholesPricer.greeks_vectorized(S, K, T, r, sigma, "call")
        for key in ("delta", "gamma", "theta", "vega", "rho", "vanna", "charm", "vomma"):
            assert len(result[key]) == n

    def test_delta_matches_scalar(self):
        for opt in ("call", "put"):
            for _ in range(20):
                S = np.random.uniform(80, 120)
                K = np.random.uniform(80, 120)
                T = np.random.uniform(0.1, 2.0)
                r = np.random.uniform(0.0, 0.1)
                sigma = np.random.uniform(0.1, 0.5)
                scalar = BlackScholesPricer.delta(S, K, T, r, sigma, opt)
                vec = BlackScholesPricer.greeks_vectorized(
                    np.array([S]), np.array([K]), np.array([T]),
                    np.array([r]), np.array([sigma]), opt,
                )
                assert abs(scalar - vec["delta"][0]) < 1e-6

    def test_gamma_matches_scalar(self):
        for _ in range(20):
            S = np.random.uniform(80, 120)
            K = np.random.uniform(80, 120)
            T = np.random.uniform(0.1, 2.0)
            r = np.random.uniform(0.0, 0.1)
            sigma = np.random.uniform(0.1, 0.5)
            scalar = BlackScholesPricer.gamma(S, K, T, r, sigma)
            vec = BlackScholesPricer.greeks_vectorized(
                np.array([S]), np.array([K]), np.array([T]),
                np.array([r]), np.array([sigma]),
            )
            assert abs(scalar - vec["gamma"][0]) < 1e-6

    def test_vega_matches_scalar(self):
        for _ in range(20):
            S = np.random.uniform(80, 120)
            K = np.random.uniform(80, 120)
            T = np.random.uniform(0.1, 2.0)
            r = np.random.uniform(0.0, 0.1)
            sigma = np.random.uniform(0.1, 0.5)
            scalar = BlackScholesPricer.vega(S, K, T, r, sigma)
            vec = BlackScholesPricer.greeks_vectorized(
                np.array([S]), np.array([K]), np.array([T]),
                np.array([r]), np.array([sigma]),
            )
            assert abs(scalar - vec["vega"][0]) < 1e-6

    def test_performance(self):
        n = 10000
        S = np.random.uniform(80, 120, n)
        K = np.full(n, 100.0)
        T = np.full(n, 1.0)
        r = np.full(n, 0.05)
        sigma = np.random.uniform(0.1, 0.5, n)
        import time
        t0 = time.perf_counter()
        BlackScholesPricer.greeks_vectorized(S, K, T, r, sigma, "call")
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.2, f"Vectorized Greeks took {elapsed:.3f}s, expected < 0.2s"


class TestSecondOrderGreeks:
    def test_vanna_range(self):
        v = BlackScholesPricer.vanna(100, 105, 1, 0.05, 0.2)
        assert abs(v) < 10.0

    def test_vomma_positive(self):
        v = BlackScholesPricer.vomma(100, 95, 1, 0.05, 0.2)
        assert v > 0

    def test_vanna_fd(self):
        S, K, T, r, sigma = 100, 105, 1, 0.05, 0.2
        ds = 0.01
        v_plus = BlackScholesPricer.vega(S, K + ds, T, r, sigma)
        v_minus = BlackScholesPricer.vega(S, K - ds, T, r, sigma)
        fd_vanna = (v_plus - v_minus) / (2 * ds)
        analytical = BlackScholesPricer.vanna(S, K, T, r, sigma)
        assert abs(fd_vanna - analytical) < 0.05

    def test_vomma_fd(self):
        S, K, T, r, sigma = 100, 105, 1, 0.05, 0.2
        ds = 0.001
        v_plus = BlackScholesPricer.vega(S, K, T, r, sigma + ds)
        v_minus = BlackScholesPricer.vega(S, K, T, r, sigma - ds)
        fd_vomma = (v_plus - v_minus) / (2 * ds)
        analytical = BlackScholesPricer.vomma(S, K, T, r, sigma)
        assert abs(fd_vomma - analytical) < 0.5

    def test_T_zero_returns_zero(self):
        assert BlackScholesPricer.vanna(100, 105, 0, 0.05, 0.2) == 0.0
        assert BlackScholesPricer.charm(100, 105, 0, 0.05, 0.2) == 0.0
        assert BlackScholesPricer.vomma(100, 105, 0, 0.05, 0.2) == 0.0


class TestJaeckelIV:
    def test_matches_standard_iv(self):
        S, K, T, r, sigma = 100, 105, 1, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv_std = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        iv_jaeckel = BlackScholesPricer.implied_volatility_jaeckel(S, K, T, r, price, "call")
        assert abs(iv_std - iv_jaeckel) < 1e-6

    def test_deep_otm(self):
        S, K, T, r = 80, 120, 1, 0.05
        sigma = 0.3
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility_jaeckel(S, K, T, r, price, "call")
        assert abs(iv - sigma) < 1e-4

    def test_T_zero(self):
        assert BlackScholesPricer.implied_volatility_jaeckel(100, 105, 0, 0.05, 8.0) == 0.0

    def test_below_intrinsic(self):
        from src.layer3_strategy.bs_pricer import _IV_LOW
        result = BlackScholesPricer.implied_volatility_jaeckel(100, 80, 1, 0.05, 0.01, "call")
        assert result == _IV_LOW


class TestSelfCheckDynamic:
    def test_self_check_passes(self):
        assert BlackScholesPricer.self_check() is True