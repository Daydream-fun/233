from __future__ import annotations

import datetime
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class GreeksData:
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    dte: float = 0.0
    is_valid: bool = False
    source: str = ""
    cached_at: float = 0.0


def _parse_option_symbol(symbol: str) -> Optional[dict]:
    parts = symbol.split("-")
    if len(parts) < 5:
        return None
    underlying = parts[0] + "-" + parts[1]
    expiry_str = parts[2]
    try:
        strike = float(parts[3])
    except (ValueError, IndexError):
        return None
    option_type = "put" if parts[4] == "P" else "call"
    expiry_ts = 0.0
    if len(expiry_str) == 6:
        try:
            dt = datetime.datetime(
                2000 + int(expiry_str[:2]),
                int(expiry_str[2:4]),
                int(expiry_str[4:6]),
                8, 0, 0,
                tzinfo=datetime.timezone.utc,
            )
            expiry_ts = dt.timestamp()
        except (ValueError, IndexError):
            return None
    if expiry_ts <= 0:
        return None
    return {
        "underlying": underlying,
        "expiry": expiry_ts,
        "strike": strike,
        "option_type": option_type,
    }


class GreeksProvider:

    def __init__(
        self,
        okx_adapter=None,
        ttl: float = 300.0,
        default_iv: float = 0.6,
        risk_free_rate: float = 0.05,
    ) -> None:
        self._okx = okx_adapter
        self._ttl = ttl
        self._default_iv = default_iv
        self._r = risk_free_rate
        self._cache: Dict[str, Tuple[GreeksData, float]] = {}
        self._underlying_prices: Dict[str, float] = {}

    def set_underlying_price(self, underlying: str, price: float) -> None:
        self._underlying_prices[underlying] = price

    async def get_greeks(self, symbol: str, entry_price: float) -> GreeksData:
        now = time.time()
        cached = self._cache.get(symbol)
        if cached is not None and (now - cached[1]) < self._ttl:
            return cached[0]

        greeks = await self._try_okx_greeks(symbol)
        if greeks is not None:
            self._cache[symbol] = (greeks, now)
            return greeks

        greeks = await self._try_bs_greeks(symbol, entry_price)
        if greeks is not None:
            self._cache[symbol] = (greeks, now)
            return greeks

        greeks = GreeksData(is_valid=False, source="unavailable", cached_at=now)
        self._cache[symbol] = (greeks, now)
        return greeks

    async def _try_okx_greeks(self, symbol: str) -> Optional[GreeksData]:
        if self._okx is None:
            return None
        try:
            parsed = _parse_option_symbol(symbol)
            if parsed is None:
                return None
            chain = await self._okx.get_option_chain(parsed["underlying"])
            if chain is None:
                return None
            if chain.spot_price and chain.spot_price > 0:
                self._underlying_prices[parsed["underlying"]] = chain.spot_price
            for quote in chain.quotes:
                if quote.symbol == symbol:
                    dte = max((quote.expiry - time.time()) / 86400, 0)
                    return GreeksData(
                        delta=quote.delta,
                        gamma=quote.gamma,
                        theta=quote.theta,
                        vega=quote.vega,
                        dte=dte,
                        is_valid=True,
                        source="okx_api",
                        cached_at=time.time(),
                    )
            return None
        except Exception as exc:
            logger.warning("greeks_provider.okx_failed", symbol=symbol, error=str(exc))
            return None

    async def _try_bs_greeks(self, symbol: str, entry_price: float) -> Optional[GreeksData]:
        try:
            parsed = _parse_option_symbol(symbol)
            if parsed is None:
                return None

            K = parsed["strike"]
            T_years = max((parsed["expiry"] - time.time()) / (365.25 * 86400), 1e-10)
            option_type = parsed["option_type"]
            underlying = parsed["underlying"]

            S = self._underlying_prices.get(underlying)
            if S is None and self._okx is not None:
                try:
                    swap_symbol = underlying.split("-")[0] + "-USDT-SWAP"
                    ticker = await self._okx.get_ticker(swap_symbol)
                    S = float(ticker.get("last", 0))
                    if S and S > 0:
                        self._underlying_prices[underlying] = S
                except Exception:
                    pass

            if S is None or S <= 0:
                return None

            sigma = self._default_iv
            if entry_price > 0:
                try:
                    from src.layer3_strategy.bs_pricer import BlackScholesPricer
                    iv = BlackScholesPricer.implied_volatility(S, K, T_years, self._r, entry_price, option_type)
                    if iv > 0.001:
                        sigma = iv
                except Exception:
                    pass

            from src.layer3_strategy.bs_pricer import BlackScholesPricer
            delta = BlackScholesPricer.delta(S, K, T_years, self._r, sigma, option_type)
            gamma = BlackScholesPricer.gamma(S, K, T_years, self._r, sigma)
            theta = BlackScholesPricer.theta(S, K, T_years, self._r, sigma, option_type)
            vega = BlackScholesPricer.vega(S, K, T_years, self._r, sigma)
            dte = T_years * 365.25

            return GreeksData(
                delta=delta,
                gamma=gamma,
                theta=theta,
                vega=vega,
                dte=dte,
                is_valid=True,
                source="black_scholes",
                cached_at=time.time(),
            )
        except Exception as exc:
            logger.warning("greeks_provider.bs_failed", symbol=symbol, error=str(exc))
            return None