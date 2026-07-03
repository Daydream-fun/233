import asyncio
import hashlib
import hmac
import json
import time
from typing import Callable, Dict, List, Optional, Set

import structlog

from src.models.market_data import OrderBookDelta, OrderBookLevel

logger = structlog.get_logger(__name__)

_OKX_WS_PUBLIC = "wss://ws.okx.com:8443/ws/v5/public"
_OKX_WS_PRIVATE = "wss://ws.okx.com:8443/ws/v5/private"
_OKX_WS_SANDBOX_PUBLIC = "wss://wspap.okx.com:8443/ws/v5/public?brokerId=9999"
_OKX_WS_SANDBOX_PRIVATE = "wss://wspap.okx.com:8443/ws/v5/private?brokerId=9999"

_PING_INTERVAL = 15
_RECONNECT_BASE_DELAY = 1.0
_RECONNECT_MAX_DELAY = 30.0
_RECONNECT_MAX_ATTEMPTS = 10

_PRIVATE_CHANNELS = frozenset({"account", "positions", "orders", "orders-algo"})


class _WSRateLimiter:
    def __init__(self, max_commands_per_second: int = 4) -> None:
        self._max_per_second = max_commands_per_second
        self._timestamps: List[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self._timestamps = [t for t in self._timestamps if now - t < 1.0]
                if len(self._timestamps) < self._max_per_second:
                    self._timestamps.append(now)
                    return
            await asyncio.sleep(0.25)


class OKXWebSocketConnector:
    def __init__(
        self,
        api_key: str = "",
        secret: str = "",
        passphrase: str = "",
        sandbox: bool = False,
        ping_interval: int = _PING_INTERVAL,
        reconnect_max_attempts: int = _RECONNECT_MAX_ATTEMPTS,
    ):
        self._api_key = api_key
        self._secret = secret
        self._passphrase = passphrase
        self._sandbox = sandbox
        self._ping_interval = ping_interval
        self._reconnect_max_attempts = reconnect_max_attempts
        self._ws = None
        self._connected = False
        self._callbacks: Dict[str, List[Callable]] = {}
        self._subscribed_channels: List[Dict[str, str]] = []
        self._listen_task: Optional[asyncio.Task] = None
        self._ping_task: Optional[asyncio.Task] = None
        self._reconnect_count = 0
        self._ws_rate_limiter = _WSRateLimiter(max_commands_per_second=4)

    def _get_ws_url(self, private: bool = False) -> str:
        if private is False and self._api_key:
            private = True
        if self._sandbox:
            return _OKX_WS_SANDBOX_PRIVATE if private else _OKX_WS_SANDBOX_PUBLIC
        return _OKX_WS_PRIVATE if private else _OKX_WS_PUBLIC

    async def connect(self) -> None:
        try:
            import websockets
        except ImportError:
            logger.error("okx_ws.websockets_not_installed")
            raise

        has_private = bool(self._api_key)
        url = self._get_ws_url(private=has_private)
        try:
            self._ws = await websockets.connect(
                url,
                ping_interval=None,
                ping_timeout=None,
            )
            self._connected = True
            self._reconnect_count = 0
            logger.info("okx_ws.connected", url=url)

            if has_private:
                await self._authenticate()

            for sub in list(self._subscribed_channels):
                await self._send_subscribe(sub)

            self._listen_task = asyncio.create_task(self._listen_loop())
            self._ping_task = asyncio.create_task(self._ping_loop())

        except Exception as exc:
            self._connected = False
            logger.error("okx_ws.connect_failed", error=str(exc))
            await self._attempt_reconnect()

    async def disconnect(self) -> None:
        self._connected = False
        if self._ping_task:
            self._ping_task.cancel()
            try:
                await self._ping_task
            except asyncio.CancelledError:
                pass
            self._ping_task = None
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
            self._listen_task = None
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        logger.info("okx_ws.disconnected")

    def is_connected(self) -> bool:
        return self._connected

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        sub = {"channel": "books5", "instId": symbol}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        sub = {"channel": "books5", "instId": symbol}
        self._subscribed_channels = [s for s in self._subscribed_channels if s != sub]
        if self._connected and self._ws:
            await self._send_unsubscribe(sub)

    async def subscribe_trades(self, symbol: str) -> None:
        sub = {"channel": "trades", "instId": symbol}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    async def subscribe_account(self) -> None:
        sub = {"channel": "account"}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    async def subscribe_positions(self, underlying: str = "BTC-USD") -> None:
        sub = {"channel": "positions", "instType": "OPTION", "uly": underlying}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    async def subscribe_orders(self, instrument_type: str = "OPTION") -> None:
        sub = {"channel": "orders", "instType": instrument_type}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    async def subscribe_option_summary(self, underlying: str = "BTC-USD") -> None:
        sub = {"channel": "opt-summary", "uly": underlying}
        self._subscribed_channels.append(sub)
        if self._connected and self._ws:
            await self._send_subscribe(sub)

    def register_callback(self, channel: str, callback: Callable) -> None:
        self._callbacks.setdefault(channel, []).append(callback)

    def register_symbol_callback(self, symbol: str, callback: Callable) -> None:
        self._callbacks.setdefault(symbol, []).append(callback)

    async def _send_subscribe(self, sub: Dict[str, str]) -> None:
        msg = {"op": "subscribe", "args": [sub]}
        await self._ws_rate_limiter.acquire()
        await self._send_json(msg)
        logger.debug("okx_ws.subscribed", sub=sub)

    async def _send_unsubscribe(self, sub: Dict[str, str]) -> None:
        msg = {"op": "unsubscribe", "args": [sub]}
        await self._ws_rate_limiter.acquire()
        await self._send_json(msg)
        logger.debug("okx_ws.unsubscribed", sub=sub)

    async def _send_json(self, msg: dict) -> None:
        if self._ws:
            await self._ws.send(json.dumps(msg))

    async def _authenticate(self) -> None:
        timestamp = str(int(time.time()))
        sign = self._sign(timestamp)
        msg = {
            "op": "login",
            "args": [{
                "apiKey": self._api_key,
                "passphrase": self._passphrase,
                "timestamp": timestamp,
                "sign": sign,
            }],
        }
        await self._send_json(msg)
        logger.debug("okx_ws.auth_sent")

    def _sign(self, timestamp: str) -> str:
        message = timestamp + "GET" + "/users/self/verify"
        mac = hmac.new(
            self._secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        )
        import base64
        return base64.b64encode(mac.digest()).decode("utf-8")

    async def _listen_loop(self) -> None:
        try:
            async for raw in self._ws:
                try:
                    data = json.loads(raw)
                    self._handle_message(data)
                except json.JSONDecodeError:
                    logger.warning("okx_ws.json_decode_error", raw=raw[:200])
                except Exception as exc:
                    logger.error("okx_ws.handle_error", error=str(exc))
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if self._connected:
                logger.error("okx_ws.listen_error", error=str(exc))
                await self._attempt_reconnect()

    async def _ping_loop(self) -> None:
        try:
            while self._connected:
                await asyncio.sleep(self._ping_interval)
                if self._ws and self._connected:
                    try:
                        await self._ws.send("ping")
                    except Exception:
                        break
        except asyncio.CancelledError:
            pass

    def _handle_message(self, data: dict) -> None:
        if "event" in data:
            if data.get("event") == "error":
                logger.warning("okx_ws.event_error", code=data.get("code"), msg=data.get("msg"))
            elif data.get("event") == "login":
                if data.get("code") == "0":
                    logger.info("okx_ws.auth_success")
                else:
                    logger.error("okx_ws.auth_failed", msg=data.get("msg"))
            return

        if "data" not in data or "arg" not in data:
            return

        arg = data["arg"]
        inst_id = arg.get("instId", "")
        channel = arg.get("channel", "")

        if channel == "books5":
            for entry in data["data"]:
                delta = self._parse_books5(inst_id, entry)
                if delta:
                    for cb in self._callbacks.get(inst_id, []):
                        try:
                            cb(delta)
                        except Exception:
                            pass
                    for cb in self._callbacks.get("books5", []):
                        try:
                            cb(delta)
                        except Exception:
                            pass
        elif channel in ("account", "positions", "orders", "orders-algo", "opt-summary", "trades"):
            for cb in self._callbacks.get(channel, []):
                try:
                    cb(data)
                except Exception:
                    pass
            if inst_id:
                for cb in self._callbacks.get(inst_id, []):
                    try:
                        cb(data)
                    except Exception:
                        pass

    def _parse_books5(self, symbol: str, entry: dict) -> Optional[OrderBookDelta]:
        try:
            bids_raw = entry.get("bids", [])
            asks_raw = entry.get("asks", [])

            bids = tuple(
                OrderBookLevel(price=float(b[0]), size=float(b[1]))
                for b in bids_raw[:25]
            )
            asks = tuple(
                OrderBookLevel(price=float(a[0]), size=float(a[1]))
                for a in asks_raw[:25]
            )

            ts = float(entry.get("ts", time.time() * 1000)) / 1000.0
            seq = int(entry.get("seqId", 0))

            return OrderBookDelta(
                symbol=symbol,
                exchange_timestamp=ts,
                local_timestamp=time.time(),
                bids_delta=bids,
                asks_delta=asks,
                is_snapshot=True,
                sequence=seq,
            )
        except Exception as exc:
            logger.error("okx_ws.parse_error", symbol=symbol, error=str(exc))
            return None

    async def _attempt_reconnect(self) -> None:
        self._connected = False
        if self._listen_task:
            self._listen_task.cancel()
            self._listen_task = None
        if self._ping_task:
            self._ping_task.cancel()
            self._ping_task = None
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

        for attempt in range(self._reconnect_max_attempts):
            delay = min(
                _RECONNECT_BASE_DELAY * (2 ** attempt),
                _RECONNECT_MAX_DELAY,
            )
            logger.info(
                "okx_ws.reconnect_attempt",
                attempt=attempt + 1,
                delay=delay,
            )
            await asyncio.sleep(delay)
            try:
                await self.connect()
                if self._connected:
                    return
            except Exception as exc:
                logger.warning("okx_ws.reconnect_failed", attempt=attempt + 1, error=str(exc))

        logger.error("okx_ws.reconnect_exhausted", max_attempts=self._reconnect_max_attempts)