import numpy as np
import pytest

from src.layer3_strategy.bs_pricer import BlackScholesPricer


class TestL3EndToEnd:
    def test_vectorized_matches_scalar(self):
        S = np.array([100.0, 105.0, 95.0])
        K = np.array([100.0, 100.0, 100.0])
        T = np.array([0.25, 0.5, 1.0])
        r = np.array([0.05, 0.05, 0.05])
        sigma = np.array([0.2, 0.3, 0.4])

        vec = BlackScholesPricer.greeks_vectorized(S, K, T, r, sigma, "call")

        for i in range(len(S)):
            scalar_delta = BlackScholesPricer.delta(S[i], K[i], T[i], r[i], sigma[i], "call")
            scalar_gamma = BlackScholesPricer.gamma(S[i], K[i], T[i], r[i], sigma[i])
            scalar_vega = BlackScholesPricer.vega(S[i], K[i], T[i], r[i], sigma[i])
            assert abs(vec["delta"][i] - scalar_delta) < 1e-6
            assert abs(vec["gamma"][i] - scalar_gamma) < 1e-6
            assert abs(vec["vega"][i] - scalar_vega) < 1e-6

    def test_second_order_greeks_fd_validation(self):
        S, K, T, r, sigma = 100.0, 100.0, 0.25, 0.05, 0.2

        vanna = BlackScholesPricer.vanna(S, K, T, r, sigma, "call")
        d_sigma = 0.001
        delta_up = BlackScholesPricer.delta(S, K, T, r, sigma + d_sigma, "call")
        delta_down = BlackScholesPricer.delta(S, K, T, r, sigma - d_sigma, "call")
        vanna_fd = (delta_up - delta_down) / (2 * d_sigma)
        assert abs(vanna - vanna_fd) < 0.05

        vomma = BlackScholesPricer.vomma(S, K, T, r, sigma)
        vega_up = BlackScholesPricer.vega(S, K, T, r, sigma + d_sigma)
        vega_down = BlackScholesPricer.vega(S, K, T, r, sigma - d_sigma)
        vomma_fd = (vega_up - vega_down) / (2 * d_sigma)
        assert abs(vomma - vomma_fd) < 0.05

    def test_jaeckel_iv_consistency(self):
        S, K, T, r, sigma = 100.0, 100.0, 0.25, 0.05, 0.3
        call_price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv_standard = BlackScholesPricer.implied_volatility(S, K, T, r, call_price, "call")
        iv_jaeckel = BlackScholesPricer.implied_volatility_jaeckel(S, K, T, r, call_price, "call")
        assert abs(iv_standard - iv_jaeckel) < 1e-4
        assert abs(iv_jaeckel - sigma) < 1e-4

    def test_self_check_dynamic(self):
        assert BlackScholesPricer.self_check() is True

    def test_vectorized_performance(self):
        n = 10000
        S = np.full(n, 100.0)
        K = np.full(n, 100.0)
        T = np.full(n, 0.25)
        r = np.full(n, 0.05)
        sigma = np.full(n, 0.3)

        import time
        start = time.perf_counter()
        result = BlackScholesPricer.greeks_vectorized(S, K, T, r, sigma, "call")
        elapsed = time.perf_counter() - start

        assert len(result["delta"]) == n
        assert elapsed < 0.2, f"10000 greeks took {elapsed:.3f}s"