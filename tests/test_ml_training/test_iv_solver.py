import math
import numpy as np
import pytest
from scipy.stats import norm

from src.ml_training.data_loader_iv_solver import IVSolver


class TestIVSolver:
    def test_newton_raphson_convergence(self, known_bs_params, known_bs_prices):
        solver = IVSolver()
        p = known_bs_params
        for otype in ["call", "put"]:
            iv = solver.solve_iv(p["S"], p["K"], p["T"], p["r"], known_bs_prices[otype], otype)
            assert iv is not None, f"IV solver returned None for {otype}"
            assert abs(iv - p["sigma"]) < 1e-4, f"IV error too large: got {iv}, expected {p['sigma']}"

    def test_bisection_fallback(self):
        solver = IVSolver()
        S, K, T, r = 100.0, 100.0, 1.0, 0.05
        sigma = 0.2
        d1 = (math.log(S/K) + (r + 0.5*sigma**2)*T) / (sigma*math.sqrt(T))
        d2 = d1 - sigma*math.sqrt(T)
        call_price = S*norm.cdf(d1) - K*math.exp(-r*T)*norm.cdf(d2)
        iv = solver.solve_iv(S, K, T, r, call_price, "call")
        assert iv is not None
        assert abs(iv - sigma) < 1e-4

    def test_no_interpolation(self):
        solver = IVSolver()
        S, K, T, r = 100.0, 105.0, 0.5, 0.05
        sigma = 0.3
        d1 = (math.log(S/K) + (r + 0.5*sigma**2)*T) / (sigma*math.sqrt(T))
        d2 = d1 - sigma*math.sqrt(T)
        price = S*norm.cdf(d1) - K*math.exp(-r*T)*norm.cdf(d2)
        iv = solver.solve_iv(S, K, T, r, price, "call")
        assert iv is not None
        assert abs(iv - sigma) < 1e-4

    def test_non_convergence_nan(self):
        solver = IVSolver()
        iv = solver.solve_iv(100.0, 100.0, 1.0, 0.05, -1.0, "call")
        assert iv is None

    def test_multiple_strikes(self):
        solver = IVSolver()
        S, T, r = 100.0, 0.5, 0.05
        for sigma in [0.1, 0.2, 0.3, 0.5, 0.8]:
            for K in [90.0, 100.0, 110.0]:
                for otype in ["call", "put"]:
                    d1 = (math.log(S/K) + (r + 0.5*sigma**2)*T) / (sigma*math.sqrt(T))
                    d2 = d1 - sigma*math.sqrt(T)
                    if otype == "call":
                        price = S*norm.cdf(d1) - K*math.exp(-r*T)*norm.cdf(d2)
                    else:
                        price = K*math.exp(-r*T)*norm.cdf(-d2) - S*norm.cdf(-d1)
                    iv = solver.solve_iv(S, K, T, r, price, otype)
                    assert iv is not None, f"Failed for sigma={sigma}, K={K}, {otype}"
                    assert abs(iv - sigma) < 1e-3, f"IV error: got {iv}, expected {sigma}"