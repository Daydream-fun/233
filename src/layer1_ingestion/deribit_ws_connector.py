import asyncio
import hashlib
import hmac
import json
import time
from typing import Callable, Dict, List, Optional, Set

import structlog

from src.models.market_data import OrderBookDelta, OrderBookLevel

logger = structlog.get_logger(__name__)

_DERIBIT_WS_PUBLIC = "wss://www.deribit.com/ws/api/v2"
_DERIBIT_WS_TEST = "wss://test.deribit.com/ws/api/v2"

_PING_INTERVAL = 15
_RECONNECT_BASE_DELAY = 1.0
_RECONNECT_MAX_DELAY = 30.0
_RECONNECT_MAX_ATTEMPTS = 10


class DeribitWebSocketConnector:
    def __init__(
        self,
        api_key: str = "",
        secret: str = "",
        sandbox: bool = False,
        ping_interval: int = _PING_INTERVAL,
        reconnect_max_attempts: int = _RECONNECT_MAX_ATTEMPTS,
    ):
        self._api_key = api_key
        self._secret = secret
        self._sandbox = sandbox
        self._ping_interval = ping_interval
        self._reconnect_max_attempts = reconnect_max_attempts
        self._ws = None
        self._connected = False
        self._authenticated = False
        self._callbacks: Dict[str, List[Callable]] = {}
        self._subscribed_channels: Set[str] = set()
        self._listen_task: Optional[asyncio.Task] = None
        self._ping_task: Optional[asyncio.Task] = None
        self._request_id = 0

    def _get_ws_url(self) -> str:
        if self._sandbox:
            return _DERIBIT_WS_TEST
        return _DERIBIT_WS_PUBLIC

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    async def connect(self) -> None:
        try:
            import websockets
        except ImportError:
            logger.error("deribit_ws.websockets_not_installed")
            raise

        url = self._get_ws_url()
        try:
            self._ws = await websockets.connect(
                url,
                ping_interval=None,
                ping_timeout=None,
            )
            self._connected = True
            logger.info("deribit_ws.connected", url=url)

            if self._api_key:
                await self._authenticate()

            for channel in list(self._subscribed_channels):
                await self._send_subscribe(channel)

            self._listen_task = asyncio.create_task(self._listen_loop())
            self._ping_task = asyncio.create_task(self._ping_loop())

        except Exception as exc:
            self._connected = False
            logger.error("deribit_ws.connect_failed", error=str(exc))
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
        logger.info("deribit_ws.disconnected")

    def is_connected(self) -> bool:
        return self._connected

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        channel = f"book.{symbol}.raw"
        self._subscribed_channels.add(channel)
        if self._connected and self._ws:
            await self._send_subscribe(channel)

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        channel = f"book.{symbol}.raw"
        self._subscribed_channels.discard(channel)
        if self._connected and self._ws:
            await self._send_unsubscribe(channel)

    def register_callback(self, symbol: str, callback: Callable) -> None:
        self._callbacks.setdefault(symbol, []).append(callback)

    async def _send_subscribe(self, channel: str) -> None:
        msg = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "public/subscribe",
            "params": {"channels": [channel]},
        }
        await self._send_json(msg)
        logger.debug("deribit_ws.subscribed", channel=channel)

    async def _send_unsubscribe(self, channel: str) -> None:
        msg = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "public/unsubscribe",
            "params": {"channels": [channel]},
        }
        await self._send_json(msg)
        logger.debug("deribit_ws.unsubscribed", channel=channel)

    async def _send_json(self, msg: dict) -> None:
        if self._ws:
            await self._ws.send(json.dumps(msg))

    async def _authenticate(self) -> None:
        timestamp = int(time.time() * 1000)
        nonce = str(timestamp)
        signature = self._sign(timestamp, nonce)

        msg = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "public/auth",
            "params": {
                "grant_type": "client_signature",
                "client_id": self._api_key,
                "timestamp": timestamp,
                "signature": signature,
                "nonce": nonce,
                "data": "",
            },
        }
        await self._send_json(msg)
        logger.debug("deribit_ws.auth_sent")

    def _sign(self, timestamp: int, nonce: str) -> str:
        message = str(timestamp) + "\n" + nonce + "\n"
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
                    logger.warning("deribit_ws.json_decode_error", raw=raw[:200])
                except Exception as exc:
                    logger.error("deribit_ws.handle_error", error=str(exc))
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if self._connected:
                logger.error("deribit_ws.listen_error", error=str(exc))
                await self._attempt_reconnect()

    async def _ping_loop(self) -> None:
        try:
            while self._connected:
                await asyncio.sleep(self._ping_interval)
                if self._ws and self._connected:
                    try:
                        msg = {
                            "jsonrpc": "2.0",
                            "id": self._next_id(),
                            "method": "public/test",
                        }
                        await self._send_json(msg)
                    except Exception:
                        break
        except asyncio.CancelledError:
            pass

    def _handle_message(self, data: dict) -> None:
        if "id" in data and "result" in data:
            if data.get("result") == "ok" or isinstance(data.get("result"), dict):
                return
            if isinstance(data.get("result"), list):
                return
            return

        if "method" not in data:
            return

        method = data.get("method", "")
        if method != "subscription":
            return

        params = data.get("params", {})
        channel = params.get("channel", "")
        data_payload = params.get("data", {})

        if not channel.startswith("book."):
            return

        symbol = self._extract_symbol_from_channel(channel)
        if not symbol:
            return

        delta = self._parse_book_update(symbol, data_payload)
        if delta:
            for cb in self._callbacks.get(symbol, []):
                try:
                    cb(delta)
                except Exception:
                    pass

    def _extract_symbol_from_channel(self, channel: str) -> str:
        parts = channel.split(".")
        if len(parts) >= 2:
            return parts[1]
        return ""

    def _parse_book_update(self, symbol: str, data: dict) -> Optional[OrderBookDelta]:
        try:
            bids_raw = data.get("bids", [])
            asks_raw = data.get("asks", [])

            def _parse_level(item):
                if isinstance(item, dict):
                    return OrderBookLevel(
                        price=float(item.get("price", 0.0)),
                        size=float(item.get("amount", 0.0)),
                    )
                return OrderBookLevel(price=float(item[0]), size=float(item[1]))

            bids = tuple(_parse_level(b) for b in bids_raw[:25])
            asks = tuple(_parse_level(a) for a in asks_raw[:25])

            ts = float(data.get("timestamp", time.time() * 1000)) / 1000.0
            change_id = int(data.get("change_id", data.get("prev_change_id", 0)))

            return OrderBookDelta(
                symbol=symbol,
                exchange_timestamp=ts,
                local_timestamp=time.time(),
                bids_delta=bids,
                asks_delta=asks,
                is_snapshot="change_id" in data and "prev_change_id" not in data,
                sequence=change_id,
            )
        except Exception as exc:
            logger.error("deribit_ws.parse_error", symbol=symbol, error=str(exc))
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
                "deribit_ws.reconnect_attempt",
                attempt=attempt + 1,
                delay=delay,
            )
            await asyncio.sleep(delay)
            try:
                await self.connect()
                if self._connected:
                    return
            except Exception as exc:
                logger.warning("deribit_ws.reconnect_failed", attempt=attempt + 1, error=str(exc))

        logger.error("deribit_ws.reconnect_exhausted", max_attempts=self._reconnect_max_attempts)