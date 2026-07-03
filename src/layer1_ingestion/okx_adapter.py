import asyncio
import hashlib
import hmac
import time
from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

import ccxt.async_support as ccxt_async
import structlog

from src.infrastructure.crypto_utils import CryptoUtils
from src.infrastructure.metrics import registry as metrics_registry
from src.models.enums import DataQuality, OrderSide
from src.models.market_data import (
    OptionChainData,
    OptionQuote,
    OrderBookData,
    OrderBookLevel,
)
from src.models.position_order import AccountBalance, OrderResult, PositionData

logger = structlog.get_logger(__name__)


@runtime_checkable
class IOKXExchangeAPI(Protocol):

    async def get_option_chain(self, underlying: str) -> OptionChainData: ...

    async def get_orderbook(self, symbol: str, depth: int = 25) -> OrderBookData: ...

    async def get_dvol(self, symbol: str = "BTC-DVOL") -> float: ...

    async def submit_limit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        price: float,
    ) -> OrderResult: ...

    async def submit_market_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
    ) -> OrderResult: ...

    async def amend_order(
        self,
        order_id: str,
        symbol: str,
        new_price: Optional[float] = None,
        new_quantity: Optional[float] = None,
    ) -> OrderResult: ...

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult: ...

    async def cancel_all_orders(self, instrument_type: Optional[str] = None, underlying: Optional[str] = None) -> Dict[str, Any]: ...

    async def get_order_detail(self, order_id: str, symbol: str) -> Dict[str, Any]: ...

    async def get_open_orders(self, instrument_type: Optional[str] = None, underlying: Optional[str] = None) -> List[Dict[str, Any]]: ...

    async def get_positions(self, underlying: str) -> List[PositionData]: ...

    async def get_positions_history(self, instrument_type: Optional[str] = None, after: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]: ...

    async def get_account_balance(self) -> AccountBalance: ...

    async def get_account_config(self) -> Dict[str, Any]: ...

    async def set_leverage(self, instrument_id: str, leverage: int, mgn_mode: str = "cross") -> Dict[str, Any]: ...

    async def transfer_between_accounts(
        self,
        currency: str,
        amount: float,
        from_account: str,
        to_account: str,
    ) -> Dict[str, Any]: ...

    async def get_option_instruments(self, underlying: str = "BTC-USD", instrument_type: str = "OPTION") -> List[Dict[str, Any]]: ...

    async def get_option_summary(self, underlying: str = "BTC-USD") -> List[Dict[str, Any]]: ...

    async def get_funding_rate(self, symbol: str) -> Dict[str, Any]: ...

    async def get_mark_price(self, symbol: str, instrument_type: str = "SWAP") -> Dict[str, Any]: ...

    async def get_ticker(self, symbol: str) -> Dict[str, Any]: ...

    async def submit_algo_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: str,
        quantity: float,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        sl_trigger_price: Optional[float] = None,
        sl_order_price: Optional[float] = None,
        tp_trigger_price: Optional[float] = None,
        tp_order_price: Optional[float] = None,
    ) -> OrderResult: ...

    async def cancel_algo_order(self, algo_order_ids: List[str]) -> Dict[str, Any]: ...

    async def get_mmp_config(self, underlying: str = "BTC-USD") -> Dict[str, Any]: ...

    async def set_mmp_config(self, underlying: str, time_interval: int, frozen_interval: int, qty_limit: str, delta_limit: str) -> Dict[str, Any]: ...

    async def reset_mmp(self, underlying: str = "BTC-USD") -> Dict[str, Any]: ...

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None: ...

    async def subscribe_trades(self, symbol: str) -> None: ...

    async def subscribe_account(self) -> None: ...

    async def subscribe_positions(self, underlying: str = "BTC-USD") -> None: ...

    async def subscribe_orders(self, instrument_type: str = "OPTION") -> None: ...

    async def unsubscribe_orderbook(self, symbol: str) -> None: ...

    @property
    def is_connected(self) -> bool: ...


class _RateLimiter:

    def __init__(self, max_requests: int = 20, window_seconds: float = 2.0) -> None:
        self._semaphore = asyncio.Semaphore(max_requests)
        self._window = window_seconds
        self._timestamps: List[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            self._timestamps = [t for t in self._timestamps if now - t < self._window]
        while True:
            async with self._lock:
                now = time.monotonic()
                self._timestamps = [t for t in self._timestamps if now - t < self._window]
                if len(self._timestamps) < self._semaphore._value:
                    self._timestamps.append(now)
                    return
            await asyncio.sleep(self._window / self._semaphore._value)


class OKXAdapter:

    def __init__(
        self,
        api_key: str = "",
        secret: str = "",
        passphrase: str = "",
        encrypted_api_key: Optional[str] = None,
        encrypted_secret: Optional[str] = None,
        encrypted_passphrase: Optional[str] = None,
        encryption_key: Optional[bytes] = None,
        sandbox: bool = False,
        rate_limit_per_2s: int = 20,
        timeout_ms: int = 10000,
        redis_bus=None,
        ws_connector=None,
    ) -> None:
        if encryption_key and encrypted_api_key:
            self._api_key = CryptoUtils.decrypt(encrypted_api_key, encryption_key)
            self._secret = CryptoUtils.decrypt(encrypted_secret or "", encryption_key)
            self._passphrase = CryptoUtils.decrypt(encrypted_passphrase or "", encryption_key)
        else:
            self._api_key = api_key
            self._secret = secret
            self._passphrase = passphrase
        self._sandbox = sandbox
        self._rate_limiter = _RateLimiter(max_requests=rate_limit_per_2s, window_seconds=2.0)
        self._timeout_ms = timeout_ms
        self._redis_bus = redis_bus
        self._ws_connector = ws_connector
        self._exchange: Optional[ccxt_async.okx] = None

    async def _ensure_exchange(self) -> ccxt_async.okx:
        if self._exchange is None:
            self._exchange = ccxt_async.okx(
                {
                    "apiKey": self._api_key,
                    "secret": self._secret,
                    "password": self._passphrase,
                    "enableRateLimit": True,
                    "sandbox": self._sandbox,
                    "timeout": self._timeout_ms,
                    "options": {"defaultType": "swap"},
                }
            )
        return self._exchange

    async def close(self) -> None:
        if self._exchange is not None:
            await self._exchange.close()
            self._exchange = None

    async def _rate_limited_call(self, fn, *args, **kwargs):
        await self._rate_limiter.acquire()
        exchange = await self._ensure_exchange()
        from src.layer1_ingestion.okx_error_classifier import OKXErrorCodeClassifier, ErrorCategory
        last_exc = None
        for attempt in range(4):
            try:
                result = await fn(exchange, *args, **kwargs)
                return result
            except ccxt_async.NetworkError as exc:
                last_exc = exc
                error_code = self._extract_okx_error_code(str(exc))
                category = OKXErrorCodeClassifier.classify(error_code)
                policy = OKXErrorCodeClassifier.get_retry_policy(category)
                if policy.trigger_risk_check and self._redis_bus is not None:
                    try:
                        self._redis_bus.publish("system:alert", {
                            "alert_type": "okx_business_error",
                            "error_code": error_code,
                            "error_message": str(exc),
                            "timestamp": time.time(),
                        })
                    except Exception:
                        pass
                if policy.max_retries > 0 and attempt < policy.max_retries:
                    delay = policy.backoff_delays[min(attempt, len(policy.backoff_delays) - 1)]
                    logger.warning("okx.retry", attempt=attempt + 1, delay=delay, error=str(exc))
                    await asyncio.sleep(delay)
                    continue
                logger.error("okx.network_error", error=str(exc), category=category.value)
                raise
            except ccxt_async.ExchangeError as exc:
                last_exc = exc
                error_code = self._extract_okx_error_code(str(exc))
                category = OKXErrorCodeClassifier.classify(error_code)
                policy = OKXErrorCodeClassifier.get_retry_policy(category)
                if policy.trigger_risk_check and self._redis_bus is not None:
                    try:
                        self._redis_bus.publish("system:alert", {
                            "alert_type": "okx_business_error",
                            "error_code": error_code,
                            "error_message": str(exc),
                            "timestamp": time.time(),
                        })
                    except Exception:
                        pass
                if policy.max_retries > 0 and attempt < policy.max_retries:
                    delay = policy.backoff_delays[min(attempt, len(policy.backoff_delays) - 1)]
                    logger.warning("okx.retry", attempt=attempt + 1, delay=delay, error=str(exc))
                    await asyncio.sleep(delay)
                    continue
                logger.error("okx.exchange_error", error=str(exc), category=category.value)
                raise
        raise last_exc

    @staticmethod
    def _extract_okx_error_code(error_message: str) -> str:
        import re
        match = re.search(r'"code"\s*:\s*"(\d+)"', error_message)
        if match:
            return match.group(1)
        match = re.search(r'(\d{5,6})', error_message)
        if match:
            return match.group(1)
        return ""

    @staticmethod
    def _parse_option_instrument_id(instrument_id: str) -> Dict[str, Any]:
        parts = instrument_id.split("-")
        underlying = parts[0] + "-" + parts[1] if len(parts) >= 2 else ""
        expiry_str = parts[2] if len(parts) >= 3 else ""
        strike = float(parts[3]) if len(parts) >= 4 else 0.0
        option_type = "put" if len(parts) >= 5 and parts[4] == "P" else "call"
        expiry_ts = 0.0
        if expiry_str and len(expiry_str) == 6:
            import datetime

            dt = datetime.datetime(
                2000 + int(expiry_str[:2]),
                int(expiry_str[2:4]),
                int(expiry_str[4:6]),
                8,
                0,
                0,
                tzinfo=datetime.timezone.utc,
            )
            expiry_ts = dt.timestamp()
        return {
            "underlying": underlying,
            "expiry": expiry_ts,
            "strike": strike,
            "option_type": option_type,
        }

    async def get_option_chain(self, underlying: str = "BTC-USD") -> OptionChainData:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "get_option_chain"})
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_option_chain(underlying, **kw)
            )
            quotes: List[OptionQuote] = []
            spot_price = 0.0
            ts = time.time()
            if result and "options" in result:
                for opt in result["options"]:
                    parsed = self._parse_option_instrument_id(opt.get("symbol", ""))
                    quotes.append(
                        OptionQuote(
                            symbol=opt.get("symbol", ""),
                            strike=parsed["strike"],
                            expiry=parsed["expiry"],
                            option_type=parsed["option_type"],
                            bid=float(opt.get("bid", 0.0) or 0.0),
                            ask=float(opt.get("ask", 0.0) or 0.0),
                            implied_vol=float(opt.get("impliedVolatility", 0.0) or 0.0),
                            delta=float(opt.get("delta", 0.0) or 0.0),
                            gamma=float(opt.get("gamma", 0.0) or 0.0),
                            theta=float(opt.get("theta", 0.0) or 0.0),
                            vega=float(opt.get("vega", 0.0) or 0.0),
                            open_interest=float(opt.get("openInterest", 0.0) or 0.0),
                            volume=float(opt.get("volume", 0.0) or 0.0),
                        )
                    )
            elif isinstance(result, list):
                for opt in result:
                    parsed = self._parse_option_instrument_id(opt.get("symbol", ""))
                    quotes.append(
                        OptionQuote(
                            symbol=opt.get("symbol", ""),
                            strike=parsed["strike"],
                            expiry=parsed["expiry"],
                            option_type=parsed["option_type"],
                            bid=float(opt.get("bid", 0.0) or 0.0),
                            ask=float(opt.get("ask", 0.0) or 0.0),
                            implied_vol=float(opt.get("impliedVolatility", 0.0) or 0.0),
                            delta=float(opt.get("delta", 0.0) or 0.0),
                            gamma=float(opt.get("gamma", 0.0) or 0.0),
                            theta=float(opt.get("theta", 0.0) or 0.0),
                            vega=float(opt.get("vega", 0.0) or 0.0),
                            open_interest=float(opt.get("openInterest", 0.0) or 0.0),
                            volume=float(opt.get("volume", 0.0) or 0.0),
                        )
                    )
            if result and isinstance(result, dict):
                spot_price = float(result.get("spotPrice", 0.0) or 0.0)
                ts = float(result.get("timestamp", ts) or ts)
            return OptionChainData(
                underlying=underlying,
                spot_price=spot_price,
                timestamp=ts,
                quotes=tuple(quotes),
            )
        except Exception as exc:
            logger.error("okx.get_option_chain_failed", underlying=underlying, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "get_option_chain"})
            return OptionChainData(underlying=underlying, timestamp=time.time())

    async def get_orderbook(self, symbol: str, depth: int = 25) -> OrderBookData:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"})
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_order_book(symbol, limit=depth, **kw)
            )
            bids = tuple(
                OrderBookLevel(price=float(b[0]), size=float(b[1]))
                for b in result.get("bids", [])[:depth]
            )
            asks = tuple(
                OrderBookLevel(price=float(a[0]), size=float(a[1]))
                for a in result.get("asks", [])[:depth]
            )
            ts = float(result.get("timestamp", time.time()) or time.time())
            return OrderBookData(
                timestamp=ts,
                symbol=symbol,
                bids=bids,
                asks=asks,
            )
        except Exception as exc:
            logger.error("okx.get_orderbook_failed", symbol=symbol, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "get_orderbook"})
            return OrderBookData(timestamp=time.time(), symbol=symbol)

    async def get_dvol(self, symbol: str = "BTC-DVOL") -> float:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "get_dvol"})
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_ticker(symbol, **kw)
            )
            dvol = float(result.get("last", 0.0) or 0.0)
            logger.debug("okx.dvol_fetched", symbol=symbol, dvol=dvol)
            return dvol
        except Exception as exc:
            logger.error("okx.get_dvol_failed", symbol=symbol, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "get_dvol"})
            return 0.0

    async def submit_limit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        price: float,
    ) -> OrderResult:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "submit_limit_order"})
        try:
            ccxt_side = "buy" if side == OrderSide.BUY else "sell"
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.create_limit_order(symbol, ccxt_side, quantity, price, **kw)
            )
            return self._parse_order_result(result)
        except Exception as exc:
            logger.error("okx.submit_limit_order_failed", symbol=symbol, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "submit_limit_order"})
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

    async def submit_market_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
    ) -> OrderResult:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "submit_market_order"})
        try:
            ccxt_side = "buy" if side == OrderSide.BUY else "sell"
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.create_market_order(symbol, ccxt_side, quantity, **kw)
            )
            return self._parse_order_result(result)
        except Exception as exc:
            logger.error("okx.submit_market_order_failed", symbol=symbol, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "submit_market_order"})
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

    async def amend_order(
        self,
        order_id: str,
        symbol: str,
        new_price: Optional[float] = None,
        new_quantity: Optional[float] = None,
    ) -> OrderResult:
        try:
            params: Dict[str, Any] = {}
            if new_price is not None:
                params["newPrice"] = str(new_price)
            if new_quantity is not None:
                params["newSize"] = str(new_quantity)
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.edit_order(order_id, symbol, "limit", None, None, params, **kw)
            )
            return self._parse_order_result(result)
        except Exception as exc:
            logger.error("okx.amend_order_failed", order_id=order_id, error=str(exc))
            return OrderResult(order_id=order_id, symbol=symbol, status="rejected", timestamp=time.time())

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "cancel_order"})
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.cancel_order(order_id, symbol, **kw)
            )
            return self._parse_order_result(result)
        except Exception as exc:
            logger.error("okx.cancel_order_failed", order_id=order_id, error=str(exc))
            metrics_registry.inc_counter("avv_api_error_total", labels={"error_code": "cancel_order"})
            return OrderResult(order_id=order_id, symbol=symbol, status="rejected", timestamp=time.time())

    async def get_positions(self, underlying: str = "BTC-USD") -> List[PositionData]:
        metrics_registry.inc_counter("avv_api_call_total", labels={"endpoint": "get_positions"})
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_positions(symbols=None, params={"underlying": underlying}, **kw)
            )
            positions: List[PositionData] = []
            for pos in result:
                side = OrderSide.BUY if pos.get("side", "") == "long" else OrderSide.SELL
                positions.append(
                    PositionData(
                        symbol=pos.get("symbol", ""),
                        side=side,
                        quantity=float(pos.get("contracts", 0.0) or 0.0),
                        entry_price=float(pos.get("entryPrice", 0.0) or 0.0),
                        current_price=float(pos.get("markPrice", 0.0) or 0.0),
                        unrealized_pnl=float(pos.get("unrealizedPnl", 0.0) or 0.0),
                        delta=float(pos.get("delta", 0.0) or 0.0),
                        gamma=float(pos.get("gamma", 0.0) or 0.0),
                        theta=float(pos.get("theta", 0.0) or 0.0),
                        vega=float(pos.get("vega", 0.0) or 0.0),
                    )
                )
            return positions
        except Exception as exc:
            logger.error("okx.get_positions_failed", underlying=underlying, error=str(exc))
            return []

    async def get_account_balance(self) -> AccountBalance:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_balance(params={"account_type": "swap"}, **kw)
            )
            total = float(result.get("total", {}).get("USDT", 0.0) or 0.0)
            free = float(result.get("free", {}).get("USDT", 0.0) or 0.0)
            used = float(result.get("used", {}).get("USDT", 0.0) or 0.0)
            margin_ratio = 0.0
            if total > 0:
                margin_ratio = used / total
            return AccountBalance(
                timestamp=time.time(),
                total_equity=total,
                available_margin=free,
                used_margin=used,
                margin_ratio=margin_ratio,
            )
        except Exception as exc:
            logger.error("okx.get_account_balance_failed", error=str(exc))
            return AccountBalance(timestamp=time.time())

    async def transfer_between_accounts(
        self,
        currency: str,
        amount: float,
        from_account: str,
        to_account: str,
    ) -> Dict[str, Any]:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.transfer(currency, amount, from_account, to_account, **kw)
            )
            logger.info(
                "okx.transfer_success",
                currency=currency,
                amount=amount,
                from_account=from_account,
                to_account=to_account,
            )
            return result
        except Exception as exc:
            logger.error(
                "okx.transfer_failed",
                currency=currency,
                amount=amount,
                error=str(exc),
            )
            return {"status": "failed", "error": str(exc)}

    async def cancel_all_orders(
        self,
        instrument_type: Optional[str] = None,
        underlying: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            params: Dict[str, Any] = {}
            if instrument_type:
                params["instType"] = instrument_type
            if underlying:
                params["uly"] = underlying
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_trade_cancel_all(params=params, **kw)
            )
            logger.info("okx.cancel_all_orders", instrument_type=instrument_type, underlying=underlying)
            return result
        except Exception as exc:
            logger.error("okx.cancel_all_orders_failed", error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def get_order_detail(self, order_id: str, symbol: str) -> Dict[str, Any]:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_order(order_id, symbol, **kw)
            )
            return result
        except Exception as exc:
            logger.error("okx.get_order_detail_failed", order_id=order_id, error=str(exc))
            return {}

    async def get_open_orders(
        self,
        instrument_type: Optional[str] = None,
        underlying: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        try:
            params: Dict[str, Any] = {}
            if instrument_type:
                params["instType"] = instrument_type
            if underlying:
                params["uly"] = underlying
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_open_orders(symbol=None, params=params, **kw)
            )
            return result if isinstance(result, list) else []
        except Exception as exc:
            logger.error("okx.get_open_orders_failed", error=str(exc))
            return []

    async def get_positions_history(
        self,
        instrument_type: Optional[str] = None,
        after: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        try:
            params: Dict[str, Any] = {"limit": str(limit)}
            if instrument_type:
                params["instType"] = instrument_type
            if after:
                params["after"] = after
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_get_account_positions_history(params=params, **kw)
            )
            data = result.get("data", []) if isinstance(result, dict) else []
            return data
        except Exception as exc:
            logger.error("okx.get_positions_history_failed", error=str(exc))
            return []

    async def get_account_config(self) -> Dict[str, Any]:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_get_account_config(**kw)
            )
            return result
        except Exception as exc:
            logger.error("okx.get_account_config_failed", error=str(exc))
            return {}

    async def set_leverage(
        self,
        instrument_id: str,
        leverage: int,
        mgn_mode: str = "cross",
    ) -> Dict[str, Any]:
        try:
            params = {
                "instId": instrument_id,
                "lever": str(leverage),
                "mgnMode": mgn_mode,
            }
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_account_set_leverage(params=params, **kw)
            )
            logger.info("okx.set_leverage", instrument_id=instrument_id, leverage=leverage)
            return result
        except Exception as exc:
            logger.error("okx.set_leverage_failed", instrument_id=instrument_id, error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def get_option_instruments(
        self,
        underlying: str = "BTC-USD",
        instrument_type: str = "OPTION",
    ) -> List[Dict[str, Any]]:
        try:
            params = {"instType": instrument_type, "uly": underlying}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.public_get_public_instruments(params=params, **kw)
            )
            data = result.get("data", []) if isinstance(result, dict) else []
            return data
        except Exception as exc:
            logger.error("okx.get_option_instruments_failed", underlying=underlying, error=str(exc))
            return []

    async def get_option_summary(
        self,
        underlying: str = "BTC-USD",
    ) -> List[Dict[str, Any]]:
        try:
            params = {"uly": underlying}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.public_get_public_option_summary(params=params, **kw)
            )
            data = result.get("data", []) if isinstance(result, dict) else []
            return data
        except Exception as exc:
            logger.error("okx.get_option_summary_failed", underlying=underlying, error=str(exc))
            return []

    async def get_funding_rate(self, symbol: str) -> Dict[str, Any]:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_funding_rate(symbol, **kw)
            )
            return result
        except Exception as exc:
            logger.error("okx.get_funding_rate_failed", symbol=symbol, error=str(exc))
            return {}

    async def get_mark_price(
        self,
        symbol: str,
        instrument_type: str = "SWAP",
    ) -> Dict[str, Any]:
        try:
            params = {"instId": symbol, "instType": instrument_type}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.public_get_public_mark_price(params=params, **kw)
            )
            data = result.get("data", [{}]) if isinstance(result, dict) else [{}]
            return data[0] if data else {}
        except Exception as exc:
            logger.error("okx.get_mark_price_failed", symbol=symbol, error=str(exc))
            return {}

    async def get_ticker(self, symbol: str) -> Dict[str, Any]:
        try:
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.fetch_ticker(symbol, **kw)
            )
            return result
        except Exception as exc:
            logger.error("okx.get_ticker_failed", symbol=symbol, error=str(exc))
            return {}

    async def submit_algo_order(
        self,
        symbol: str,
        side: OrderSide,
        order_type: str,
        quantity: float,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        sl_trigger_price: Optional[float] = None,
        sl_order_price: Optional[float] = None,
        tp_trigger_price: Optional[float] = None,
        tp_order_price: Optional[float] = None,
    ) -> OrderResult:
        try:
            ccxt_side = "buy" if side == OrderSide.BUY else "sell"
            params: Dict[str, Any] = {
                "tdMode": "cross",
                "side": ccxt_side,
                "ordType": order_type,
                "sz": str(quantity),
            }
            if price is not None:
                params["px"] = str(price)
            if trigger_price is not None:
                params["triggerPx"] = str(trigger_price)
            if sl_trigger_price is not None:
                params["slTriggerPx"] = str(sl_trigger_price)
            if sl_order_price is not None:
                params["slOrdPx"] = str(sl_order_price)
            if tp_trigger_price is not None:
                params["tpTriggerPx"] = str(tp_trigger_price)
            if tp_order_price is not None:
                params["tpOrdPx"] = str(tp_order_price)
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_trade_order_algo(params=params, **kw)
            )
            data = result.get("data", [{}]) if isinstance(result, dict) else [{}]
            algo_id = data[0].get("algoId", "") if data else ""
            return OrderResult(
                order_id=str(algo_id),
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                status="pending",
                timestamp=time.time(),
            )
        except Exception as exc:
            logger.error("okx.submit_algo_order_failed", symbol=symbol, error=str(exc))
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

    async def cancel_algo_order(self, algo_order_ids: List[str]) -> Dict[str, Any]:
        try:
            params = {"algoClOrdIds": algo_order_ids}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_trade_cancel_algos(params=params, **kw)
            )
            logger.info("okx.cancel_algo_order", count=len(algo_order_ids))
            return result
        except Exception as exc:
            logger.error("okx.cancel_algo_order_failed", error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def get_mmp_config(self, underlying: str = "BTC-USD") -> Dict[str, Any]:
        try:
            params = {"uly": underlying}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_get_account_mmp_config(params=params, **kw)
            )
            data = result.get("data", [{}]) if isinstance(result, dict) else [{}]
            return data[0] if data else {}
        except Exception as exc:
            logger.error("okx.get_mmp_config_failed", underlying=underlying, error=str(exc))
            return {}

    async def set_mmp_config(
        self,
        underlying: str,
        time_interval: int,
        frozen_interval: int,
        qty_limit: str,
        delta_limit: str,
    ) -> Dict[str, Any]:
        try:
            params = {
                "uly": underlying,
                "timeInterval": str(time_interval),
                "frozenInterval": str(frozen_interval),
                "qtyLimit": qty_limit,
                "deltaLimit": delta_limit,
            }
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_account_mmp_config(params=params, **kw)
            )
            logger.info("okx.set_mmp_config", underlying=underlying)
            return result
        except Exception as exc:
            logger.error("okx.set_mmp_config_failed", underlying=underlying, error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def reset_mmp(self, underlying: str = "BTC-USD") -> Dict[str, Any]:
        try:
            params = {"uly": underlying}
            result = await self._rate_limited_call(
                lambda ex, **kw: ex.private_post_account_mmp_reset(params=params, **kw)
            )
            logger.info("okx.reset_mmp", underlying=underlying)
            return result
        except Exception as exc:
            logger.error("okx.reset_mmp_failed", underlying=underlying, error=str(exc))
            return {"status": "failed", "error": str(exc)}

    async def connect(self) -> None:
        exchange = await self._ensure_exchange()
        logger.info("okx.connected", sandbox=self._sandbox)

    async def disconnect(self) -> None:
        await self.close()
        logger.info("okx.disconnected")

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        if self._ws_connector:
            await self._ws_connector.subscribe_orderbook(symbol, depth)
        else:
            logger.info("okx.subscribe_orderbook_no_ws", symbol=symbol)

    async def subscribe_trades(self, symbol: str) -> None:
        if self._ws_connector:
            await self._ws_connector.subscribe_trades(symbol)
        else:
            logger.info("okx.subscribe_trades_no_ws", symbol=symbol)

    async def subscribe_account(self) -> None:
        if self._ws_connector:
            await self._ws_connector.subscribe_account()
        else:
            logger.info("okx.subscribe_account_no_ws")

    async def subscribe_positions(self, underlying: str = "BTC-USD") -> None:
        if self._ws_connector:
            await self._ws_connector.subscribe_positions(underlying)
        else:
            logger.info("okx.subscribe_positions_no_ws", underlying=underlying)

    async def subscribe_orders(self, instrument_type: str = "OPTION") -> None:
        if self._ws_connector:
            await self._ws_connector.subscribe_orders(instrument_type)
        else:
            logger.info("okx.subscribe_orders_no_ws", instrument_type=instrument_type)

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        if self._ws_connector:
            await self._ws_connector.unsubscribe_orderbook(symbol)
        else:
            logger.info("okx.unsubscribe_orderbook_no_ws", symbol=symbol)

    @property
    def is_connected(self) -> bool:
        return self._exchange is not None

    @staticmethod
    def _parse_order_result(result: Dict[str, Any]) -> OrderResult:
        side = OrderSide.BUY if result.get("side", "") == "buy" else OrderSide.SELL
        return OrderResult(
            order_id=str(result.get("id", "")),
            symbol=str(result.get("symbol", "")),
            side=side,
            order_type=str(result.get("type", "limit")),
            quantity=float(result.get("amount", 0.0) or 0.0),
            filled_quantity=float(result.get("filled", 0.0) or 0.0),
            price=float(result.get("price", 0.0) or 0.0),
            avg_fill_price=float(result.get("average", 0.0) or 0.0),
            status=str(result.get("status", "pending")),
            timestamp=float(result.get("timestamp", time.time()) or time.time()),
            fee=float(result.get("fee", {}).get("cost", 0.0) or 0.0),
        )