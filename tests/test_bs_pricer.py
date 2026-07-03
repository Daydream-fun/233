import math

import numpy as np
import pytest
from scipy.stats import norm

from src.layer3_strategy.bs_pricer import BlackScholesPricer


class TestBSPricerCall:
    def test_call_atm(self):
        c = BlackScholesPricer.price(100, 100, 1.0, 0.05, 0.2, "call")
        assert abs(c - 10.4506) < 0.01

    def test_call_otm(self):
        c = BlackScholesPricer.price(100, 105, 1.0, 0.05, 0.2, "call")
        assert abs(c - 8.0214) < 0.01

    def test_call_itm(self):
        c = BlackScholesPricer.price(100, 95, 1.0, 0.05, 0.2, "call")
        assert abs(c - 13.3465) < 0.01

    def test_call_deep_itm(self):
        c = BlackScholesPricer.price(100, 50, 1.0, 0.05, 0.2, "call")
        intrinsic = 100 - 50 * math.exp(-0.05)
        assert abs(c - intrinsic) < 1.0

    def test_call_deep_otm(self):
        c = BlackScholesPricer.price(100, 200, 1.0, 0.05, 0.2, "call")
        assert c < 0.01


class TestBSPricerPut:
    def test_put_atm(self):
        p = BlackScholesPricer.price(100, 100, 1.0, 0.05, 0.2, "put")
        assert abs(p - 5.5735) < 0.01

    def test_put_otm(self):
        p = BlackScholesPricer.price(100, 95, 1.0, 0.05, 0.2, "put")
        assert abs(p - 3.7133) < 0.01

    def test_put_itm(self):
        p = BlackScholesPricer.price(100, 105, 1.0, 0.05, 0.2, "put")
        assert abs(p - 7.9004) < 0.01

    def test_put_deep_itm(self):
        p = BlackScholesPricer.price(100, 200, 1.0, 0.05, 0.2, "put")
        intrinsic = 200 * math.exp(-0.05) - 100
        assert abs(p - intrinsic) < 1.0


class TestPutCallParity:
    def test_parity_atm(self):
        S, K, T, r, sigma = 100, 100, 1.0, 0.05, 0.2
        c = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        p = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        lhs = c - p
        rhs = S - K * math.exp(-r * T)
        assert abs(lhs - rhs) < 1e-6

    def test_parity_otm(self):
        S, K, T, r, sigma = 100, 105, 1.0, 0.05, 0.2
        c = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        p = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        lhs = c - p
        rhs = S - K * math.exp(-r * T)
        assert abs(lhs - rhs) < 1e-6

    def test_parity_itm(self):
        S, K, T, r, sigma = 100, 95, 1.0, 0.05, 0.2
        c = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        p = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        lhs = c - p
        rhs = S - K * math.exp(-r * T)
        assert abs(lhs - rhs) < 1e-6

    def test_parity_multiple_strikes(self):
        S, T, r, sigma = 100, 1.0, 0.05, 0.2
        for K in [80, 90, 95, 100, 105, 110, 120]:
            c = BlackScholesPricer.price(S, K, T, r, sigma, "call")
            p = BlackScholesPricer.price(S, K, T, r, sigma, "put")
            lhs = c - p
            rhs = S - K * math.exp(-r * T)
            assert abs(lhs - rhs) < 1e-6, f"Parity failed at K={K}"


class TestBSBoundaryConditions:
    def test_near_zero_expiry_call_itm(self):
        c = BlackScholesPricer.price(110, 100, 1e-10, 0.05, 0.2, "call")
        assert abs(c - 10.0) < 0.01

    def test_near_zero_expiry_call_otm(self):
        c = BlackScholesPricer.price(90, 100, 1e-10, 0.05, 0.2, "call")
        assert abs(c) < 0.01

    def test_near_zero_expiry_put_itm(self):
        p = BlackScholesPricer.price(90, 100, 1e-10, 0.05, 0.2, "put")
        assert abs(p - 10.0) < 0.01

    def test_near_zero_expiry_put_otm(self):
        p = BlackScholesPricer.price(110, 100, 1e-10, 0.05, 0.2, "put")
        assert abs(p) < 0.01

    def test_zero_expiry_call_itm(self):
        c = BlackScholesPricer.price(110, 100, 0.0, 0.05, 0.2, "call")
        assert c == 10.0

    def test_zero_expiry_call_otm(self):
        c = BlackScholesPricer.price(90, 100, 0.0, 0.05, 0.2, "call")
        assert c == 0.0

    def test_zero_expiry_put_itm(self):
        p = BlackScholesPricer.price(90, 100, 0.0, 0.05, 0.2, "put")
        assert p == 10.0

    def test_zero_expiry_put_otm(self):
        p = BlackScholesPricer.price(110, 100, 0.0, 0.05, 0.2, "put")
        assert p == 0.0

    def test_low_volatility_call(self):
        c = BlackScholesPricer.price(100, 100, 1.0, 0.05, 0.001, "call")
        intrinsic = max(100 - 100 * math.exp(-0.05), 0)
        assert abs(c - intrinsic) < 0.5

    def test_low_volatility_put(self):
        p = BlackScholesPricer.price(100, 100, 1.0, 0.05, 0.001, "put")
        intrinsic = max(100 * math.exp(-0.05) - 100, 0)
        assert abs(p - intrinsic) < 0.5


class TestBSGreeks:
    def test_call_delta_range(self):
        d = BlackScholesPricer.delta(100, 100, 1.0, 0.05, 0.2, "call")
        assert 0.0 < d < 1.0

    def test_put_delta_range(self):
        d = BlackScholesPricer.delta(100, 100, 1.0, 0.05, 0.2, "put")
        assert -1.0 < d < 0.0

    def test_call_put_delta_relation(self):
        dc = BlackScholesPricer.delta(100, 100, 1.0, 0.05, 0.2, "call")
        dp = BlackScholesPricer.delta(100, 100, 1.0, 0.05, 0.2, "put")
        assert abs(dc - dp - 1.0) < 1e-10

    def test_gamma_positive(self):
        g = BlackScholesPricer.gamma(100, 100, 1.0, 0.05, 0.2)
        assert g > 0

    def test_vega_positive(self):
        v = BlackScholesPricer.vega(100, 100, 1.0, 0.05, 0.2)
        assert v > 0

    def test_call_theta_negative(self):
        t = BlackScholesPricer.theta(100, 100, 1.0, 0.05, 0.2, "call")
        assert t < 0

    def test_rho_positive_call(self):
        r = BlackScholesPricer.rho(100, 100, 1.0, 0.05, 0.2, "call")
        assert r > 0

    def test_greeks_dict_keys(self):
        g = BlackScholesPricer.greeks(100, 100, 1.0, 0.05, 0.2, "call")
        assert set(g.keys()) == {"delta", "gamma", "theta", "vega", "rho"}

    def test_zero_expiry_delta_call_itm(self):
        d = BlackScholesPricer.delta(110, 100, 0.0, 0.05, 0.2, "call")
        assert d == 1.0

    def test_zero_expiry_delta_call_otm(self):
        d = BlackScholesPricer.delta(90, 100, 0.0, 0.05, 0.2, "call")
        assert d == 0.0

    def test_zero_expiry_delta_put_itm(self):
        d = BlackScholesPricer.delta(90, 100, 0.0, 0.05, 0.2, "put")
        assert d == -1.0

    def test_zero_expiry_gamma_zero(self):
        g = BlackScholesPricer.gamma(100, 100, 0.0, 0.05, 0.2)
        assert g == 0.0

    def test_zero_expiry_vega_zero(self):
        v = BlackScholesPricer.vega(100, 100, 0.0, 0.05, 0.2)
        assert v == 0.0


class TestBSSelfCheck:
    def test_self_check_passes(self):
        assert BlackScholesPricer.self_check() is True