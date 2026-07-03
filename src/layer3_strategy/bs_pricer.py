import math

import numpy as np
from scipy.stats import norm
import structlog

logger = structlog.get_logger(__name__)

_IV_LOW = 0.001
_IV_HIGH = 5.0
_NR_TOL = 1e-6
_NR_MAX_ITER = 100
_VEGA_FLOOR = 1e-10
_BISECT_TOL = 1e-8
_BISECT_MAX_ITER = 200


class BlackScholesPricer:

    @staticmethod
    def _d1_d2(S: float, K: float, T: float, r: float, sigma: float):
        sqrt_T = math.sqrt(T)
        d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrt_T)
        d2 = d1 - sigma * sqrt_T
        return d1, d2

    @staticmethod
    def price(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            if option_type == "call":
                return float(max(S - K, 0.0))
            else:
                return float(max(K - S, 0.0))
        d1, d2 = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        if option_type == "call":
            return float(S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2))
        else:
            return float(K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1))

    @staticmethod
    def implied_volatility(S: float, K: float, T: float, r: float, market_price: float, option_type: str = "call") -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        market_price = np.float64(market_price)
        if T <= 0.0:
            logger.warning("implied_volatility called with T<=0", T=T)
            return 0.0
        intrinsic = max(S - K, 0.0) if option_type == "call" else max(K - S, 0.0)
        if float(market_price) <= intrinsic + 1e-10:
            logger.warning("market_price at or below intrinsic", market_price=float(market_price), intrinsic=intrinsic)
            return _IV_LOW
        sigma = 0.5
        for i in range(_NR_MAX_ITER):
            bs_price = BlackScholesPricer.price(float(S), float(K), float(T), float(r), sigma, option_type)
            diff = bs_price - float(market_price)
            if abs(diff) < _NR_TOL:
                return sigma
            vega = BlackScholesPricer.vega(float(S), float(K), float(T), float(r), sigma)
            if vega < _VEGA_FLOOR:
                logger.info("vega_below_floor_fallback_bisection", iteration=i, vega=vega)
                return BlackScholesPricer._bisection_iv(float(S), float(K), float(T), float(r), float(market_price), option_type)
            sigma = sigma - diff / vega
            sigma = max(_IV_LOW, min(_IV_HIGH, sigma))
        logger.warning("newton_raphson_no_convergence_fallback_bisection")
        return BlackScholesPricer._bisection_iv(float(S), float(K), float(T), float(r), float(market_price), option_type)

    @staticmethod
    def _bisection_iv(S: float, K: float, T: float, r: float, market_price: float, option_type: str = "call") -> float:
        sigma_low = _IV_LOW
        sigma_high = _IV_HIGH
        for _ in range(_BISECT_MAX_ITER):
            sigma_mid = (sigma_low + sigma_high) / 2.0
            bs_price = BlackScholesPricer.price(S, K, T, r, sigma_mid, option_type)
            if abs(bs_price - market_price) < _BISECT_TOL:
                return sigma_mid
            if bs_price < market_price:
                sigma_low = sigma_mid
            else:
                sigma_high = sigma_mid
            if (sigma_high - sigma_low) < _BISECT_TOL:
                return sigma_mid
        return (sigma_low + sigma_high) / 2.0

    @staticmethod
    def delta(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            if option_type == "call":
                return 1.0 if S > K else 0.0
            else:
                return -1.0 if S < K else 0.0
        d1, _ = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        if option_type == "call":
            return float(norm.cdf(d1))
        else:
            return float(norm.cdf(d1) - 1.0)

    @staticmethod
    def gamma(S: float, K: float, T: float, r: float, sigma: float) -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            return 0.0
        d1, _ = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        sqrt_T = math.sqrt(float(T))
        return float(norm.pdf(d1) / (S * sigma * sqrt_T))

    @staticmethod
    def theta(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            return 0.0
        d1, d2 = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        sqrt_T = math.sqrt(float(T))
        term1 = -(S * norm.pdf(d1) * sigma) / (2.0 * sqrt_T)
        if option_type == "call":
            return float(term1 - r * K * math.exp(-r * float(T)) * norm.cdf(d2))
        else:
            return float(term1 + r * K * math.exp(-r * float(T)) * norm.cdf(-d2))

    @staticmethod
    def vega(S: float, K: float, T: float, r: float, sigma: float) -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            return 0.0
        d1, _ = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        return float(S * math.sqrt(float(T)) * norm.pdf(d1))

    @staticmethod
    def rho(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        S = np.float64(S)
        K = np.float64(K)
        T = np.float64(T)
        r = np.float64(r)
        sigma = np.float64(sigma)
        if T <= 0.0:
            return 0.0
        _, d2 = BlackScholesPricer._d1_d2(float(S), float(K), float(T), float(r), float(sigma))
        if option_type == "call":
            return float(K * float(T) * math.exp(-r * float(T)) * norm.cdf(d2))
        else:
            return float(-K * float(T) * math.exp(-r * float(T)) * norm.cdf(-d2))

    @staticmethod
    def greeks(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> dict:
        return {
            "delta": BlackScholesPricer.delta(S, K, T, r, sigma, option_type),
            "gamma": BlackScholesPricer.gamma(S, K, T, r, sigma),
            "theta": BlackScholesPricer.theta(S, K, T, r, sigma, option_type),
            "vega": BlackScholesPricer.vega(S, K, T, r, sigma),
            "rho": BlackScholesPricer.rho(S, K, T, r, sigma, option_type),
        }

    @staticmethod
    def vanna(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        if T <= 0.0:
            return 0.0
        d1, d2 = BlackScholesPricer._d1_d2(S, K, T, r, sigma)
        return float(-norm.pdf(d1) * d2 / sigma)

    @staticmethod
    def charm(S: float, K: float, T: float, r: float, sigma: float, option_type: str = "call") -> float:
        if T <= 0.0:
            return 0.0
        d1, d2 = BlackScholesPricer._d1_d2(S, K, T, r, sigma)
        sqrt_T = math.sqrt(T)
        term1 = -norm.pdf(d1) * (2 * r * T + d1 * sigma * sqrt_T) / (2 * T * sigma * sqrt_T)
        if option_type == "call":
            return float(term1 + r * K * math.exp(-r * T) * norm.cdf(d2))
        else:
            return float(term1 - r * K * math.exp(-r * T) * norm.cdf(-d2))

    @staticmethod
    def vomma(S: float, K: float, T: float, r: float, sigma: float) -> float:
        if T <= 0.0:
            return 0.0
        d1, d2 = BlackScholesPricer._d1_d2(S, K, T, r, sigma)
        return float(S * math.sqrt(T) * norm.pdf(d1) * d1 * d2 / sigma)

    @staticmethod
    def greeks_vectorized(S: np.ndarray, K: np.ndarray, T: np.ndarray, r: np.ndarray, sigma: np.ndarray, option_type: str = "call") -> dict:
        S = np.asarray(S, dtype=np.float64)
        K = np.asarray(K, dtype=np.float64)
        T = np.asarray(T, dtype=np.float64)
        r = np.asarray(r, dtype=np.float64)
        sigma = np.asarray(sigma, dtype=np.float64)

        safe_T = np.where(T > 0, T, 1.0)
        safe_sigma = np.where(sigma > 0, sigma, 1e-10)
        safe_S = np.where(S > 0, S, 1e-10)
        safe_K = np.where(K > 0, K, 1e-10)

        sqrt_T = np.sqrt(safe_T)
        d1 = (np.log(safe_S / safe_K) + (r + 0.5 * safe_sigma ** 2) * safe_T) / (safe_sigma * sqrt_T)
        d2 = d1 - safe_sigma * sqrt_T

        cdf_d1 = norm.cdf(d1)
        cdf_d2 = norm.cdf(d2)
        cdf_neg_d1 = norm.cdf(-d1)
        cdf_neg_d2 = norm.cdf(-d2)
        pdf_d1 = norm.pdf(d1)
        pdf_d2 = norm.pdf(d2)
        exp_rT = np.exp(-r * safe_T)

        is_call = (option_type == "call")
        is_expired = (T <= 0)

        delta_call = cdf_d1
        delta_put = cdf_d1 - 1.0
        delta = np.where(is_call, delta_call, delta_put)

        gamma = np.where(is_expired, 0.0, pdf_d1 / (safe_S * safe_sigma * sqrt_T))

        theta_call = -(safe_S * pdf_d1 * safe_sigma) / (2 * sqrt_T) - r * safe_K * exp_rT * cdf_d2
        theta_put = -(safe_S * pdf_d1 * safe_sigma) / (2 * sqrt_T) + r * safe_K * exp_rT * cdf_neg_d2
        theta = np.where(is_call, theta_call, theta_put)

        vega = np.where(is_expired, 0.0, safe_S * sqrt_T * pdf_d1)

        rho_call = safe_K * safe_T * exp_rT * cdf_d2
        rho_put = -safe_K * safe_T * exp_rT * cdf_neg_d2
        rho = np.where(is_call, rho_call, rho_put)

        vanna_val = np.where(is_expired, 0.0, -pdf_d1 * d2 / safe_sigma)

        charm_call = -pdf_d1 * (2 * r * safe_T + d1 * safe_sigma * sqrt_T) / (2 * safe_T * safe_sigma * sqrt_T) + r * safe_K * exp_rT * cdf_d2
        charm_put = -pdf_d1 * (2 * r * safe_T + d1 * safe_sigma * sqrt_T) / (2 * safe_T * safe_sigma * sqrt_T) - r * safe_K * exp_rT * cdf_neg_d2
        charm_val = np.where(is_call, charm_call, charm_put)

        vomma_val = np.where(is_expired, 0.0, safe_S * sqrt_T * pdf_d1 * d1 * d2 / safe_sigma)

        return {
            "delta": delta,
            "gamma": gamma,
            "theta": theta,
            "vega": vega,
            "rho": rho,
            "vanna": vanna_val,
            "charm": charm_val,
            "vomma": vomma_val,
        }

    @staticmethod
    def implied_volatility_jaeckel(S: float, K: float, T: float, r: float, market_price: float, option_type: str = "call") -> float:
        if T <= 0.0:
            return 0.0
        intrinsic = max(S - K, 0.0) if option_type == "call" else max(K - S, 0.0)
        if market_price <= intrinsic + 1e-10:
            return _IV_LOW

        forward = S * math.exp(r * T)
        if option_type == "put":
            adjusted_price = market_price + forward - K * math.exp(-r * T)
        else:
            adjusted_price = market_price

        if adjusted_price <= 0:
            return _IV_LOW

        x = math.log(forward / K)
        if abs(x) < 1e-10:
            sigma = math.sqrt(2 * math.pi) * adjusted_price / (forward * math.sqrt(T))
        else:
            sigma = math.sqrt(abs(2 * x) / T)

        sigma = max(_IV_LOW, min(_IV_HIGH, sigma))

        for i in range(_NR_MAX_ITER):
            bs_price = BlackScholesPricer.price(S, K, T, r, sigma, option_type)
            diff = bs_price - market_price
            if abs(diff) < _NR_TOL:
                return sigma
            v = BlackScholesPricer.vega(S, K, T, r, sigma)
            if v < _VEGA_FLOOR:
                return BlackScholesPricer._bisection_iv(S, K, T, r, market_price, option_type)
            step = diff / v
            if abs(step) > 2.0 * sigma:
                return BlackScholesPricer._bisection_iv(S, K, T, r, market_price, option_type)
            sigma = sigma - step
            sigma = max(_IV_LOW, min(_IV_HIGH, sigma))

        return BlackScholesPricer._bisection_iv(S, K, T, r, market_price, option_type)

    @staticmethod
    def self_check() -> bool:
        S, K, T, r, sigma = 100.0, 105.0, 1.0, 0.05, 0.2
        call_price = BlackScholesPricer.price(S, K, T, r, sigma, "call")
        put_price = BlackScholesPricer.price(S, K, T, r, sigma, "put")
        parity_lhs = call_price - put_price
        parity_rhs = S - K * math.exp(-r * T)
        parity_ok = abs(parity_lhs - parity_rhs) < 1e-6

        iv_call = BlackScholesPricer.implied_volatility(S, K, T, r, call_price, "call")
        iv_put = BlackScholesPricer.implied_volatility(S, K, T, r, put_price, "put")
        iv_call_ok = abs(iv_call - sigma) < 1e-4
        iv_put_ok = abs(iv_put - sigma) < 1e-4

        iv_jaeckel_call = BlackScholesPricer.implied_volatility_jaeckel(S, K, T, r, call_price, "call")
        iv_jaeckel_put = BlackScholesPricer.implied_volatility_jaeckel(S, K, T, r, put_price, "put")
        iv_jaeckel_ok = abs(iv_jaeckel_call - sigma) < 1e-4 and abs(iv_jaeckel_put - sigma) < 1e-4

        g = BlackScholesPricer.greeks(S, K, T, r, sigma, "call")
        delta_ok = abs(g["delta"] - norm.cdf((math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T)))) < 1e-6
        gamma_ok = g["gamma"] > 0
        vega_ok = g["vega"] > 0

        vanna_val = BlackScholesPricer.vanna(S, K, T, r, sigma)
        vanna_ok = abs(vanna_val) < 10.0
        vomma_val = BlackScholesPricer.vomma(S, K, T, r, sigma)
        vomma_ok = abs(vomma_val) < 100.0

        all_ok = parity_ok and iv_call_ok and iv_put_ok and iv_jaeckel_ok and delta_ok and gamma_ok and vega_ok and vanna_ok and vomma_ok
        if not all_ok:
            logger.error(
                "bs_pricer_self_check_failed",
                call_price=call_price, put_price=put_price,
                parity_ok=parity_ok, iv_call_ok=iv_call_ok, iv_put_ok=iv_put_ok,
                iv_jaeckel_ok=iv_jaeckel_ok, delta_ok=delta_ok, gamma_ok=gamma_ok,
                vega_ok=vega_ok, vanna_ok=vanna_ok, vomma_ok=vomma_ok,
            )
        else:
            logger.info("bs_pricer_self_check_passed", call_price=call_price, put_price=put_price,
                        iv_call=iv_call, iv_put=iv_put, iv_jaeckel_call=iv_jaeckel_call)
        return all_ok