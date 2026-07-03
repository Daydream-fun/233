import math

import pytest

from src.layer3_strategy.bs_pricer import BlackScholesPricer


class TestIVNewtonRaphson:
    def test_recover_sigma_call(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert abs(iv - 0.2) < 1e-4

    def test_recover_sigma_put(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "put")
        assert abs(iv - 0.2) < 1e-4

    def test_recover_sigma_otm_call(self):
        S, K, T, r, sigma = 100, 105, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert abs(iv - 0.2) < 1e-4

    def test_recover_sigma_itm_put(self):
        S, K, T, r, sigma = 100, 95, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "put")
        assert abs(iv - 0.2) < 1e-4

    def test_recover_high_vol(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 1.0
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert abs(iv - 1.0) < 1e-4

    def test_recover_low_vol(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 0.05
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert abs(iv - 0.05) < 1e-3

    def test_multiple_strikes_roundtrip(self):
        S, T, r, sigma = 100, 1.0, 0.05, 0.2
        for K in [90, 95, 100, 105, 110]:
            for opt in ["call", "put"]:
                price = BlackScholesPricer.price(S, K, T, r, sigma, opt)
                iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, opt)
                assert abs(iv - sigma) < 1e-4, f"IV roundtrip failed K={K} opt={opt}"


class TestIVBisectionFallback:
    def test_deep_itm_call_vega_small(self):
        S, K, T, r, sigma = 130, 100, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert abs(iv - 0.2) < 0.01

    def test_near_zero_expiry_fallback(self):
        S, K, T, r, sigma = 100, 100, 0.001, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert iv > 0


class TestIVEdgeCases:
    def test_market_price_at_intrinsic(self):
        iv = BlackScholesPricer.implied_volatility(110, 100, 1.0, 0.05, 10.0, "call")
        assert iv == 0.001

    def test_market_price_below_intrinsic(self):
        iv = BlackScholesPricer.implied_volatility(110, 100, 1.0, 0.05, 5.0, "call")
        assert iv == 0.001

    def test_zero_expiry_returns_zero(self):
        iv = BlackScholesPricer.implied_volatility(100, 100, 0.0, 0.05, 5.0, "call")
        assert iv == 0.0

    def test_iv_output_within_bounds(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 0.2
        price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        iv = BlackScholesPricer.implied_volatility(S, K, T, r, price, "call")
        assert 0.001 <= iv <= 5.0