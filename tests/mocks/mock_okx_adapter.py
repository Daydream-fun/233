import asyncio
import time
from typing import Any, Dict, List, Optional

from src.models.enums import OrderSide
from src.models.market_data import OptionChainData, OptionQuote, OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult, PositionData, AccountBalance


class MockOKXAdapter:

    def __init__(self, **kwargs) -> None:
        self._connected = False
        self._call_counts: Dict[str, int] = {}
        self._custom_responses: Dict[str, Any] = {}
        self._ws_queues: Dict[str, asyncio.Queue] = {
            "orderbook": asyncio.Queue(),
            "trades": asyncio.Queue(),
            "account": asyncio.Queue(),
            "positions": asyncio.Queue(),
            "orders": asyncio.Queue(),
        }
        self._delay_seconds: float = kwargs.get("delay_seconds", 0.0)
        self._default_balance = AccountBalance(
            timestamp=time.time(),
            total_equity=100000.0,
            available_margin=85000.0,
            used_margin=15000.0,
            margin_ratio=0.15,
        )
        self._mmp_frozen: bool = kwargs.get("mmp_frozen", False)
        self._order_counter: int = 0
        self._open_orders: List[Dict[str, Any]] = []
        self._positions: List[PositionData] = []

    def set_response(self, method_name: str, response: Any) -> None:
        self._custom_responses[method_name] = response

    def _increment(self, method_name: str) -> None:
        self._call_counts[method_name] = self._call_counts.get(method_name, 0) + 1

    def get_call_count(self, method_name: str) -> int:
        return self._call_counts.get(method_name, 0)

    async def _maybe_delay(self) -> None:
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)

    def _next_order_id(self) -> str:
        self._order_counter += 1
        return f"mock-order-{self._order_counter:06d}"

    def _default_option_chain(self, underlying: str) -> OptionChainData:
        quotes = []
        for strike in [95000, 97000, 100000, 103000, 105000]:
            quotes.append(OptionQuote(
                symbol=f"{underlying}-{strike}-P",
                strike=float(strike),
                expiry=time.time() + 30 * 86400,
                option_type="put",
                bid=0.5,
                ask=0.6,
                implied_vol=0.6,
                delta=-0.02,
                gamma=0.001,
                theta=-0.01,
                vega=10.0,
                open_interest=500.0,
                volume=100.0,
            ))
            quotes.append(OptionQuote(
                symbol=f"{underlying}-{strike}-C",
                strike=float(strike),
                expiry=time.time() + 30 * 86400,
                option_type="call",
                bid=0.6,
                ask=0.7,
                implied_vol=0.55,
                delta=0.05,
                gamma=0.001,
                theta=-0.008,
                vega=10.0,
                open_interest=400.0,
                volume=80.0,
            ))
        return OptionChainData(
            underlying=underlying,
            spot_price=100000.0,
            timestamp=time.time(),
            quotes=tuple(quotes),
        )

    def _default_orderbook(self, symbol: str, depth: int) -> OrderBookData:
        bids = tuple(
            OrderBookLevel(price=50000.0 - i * 0.5, size=10.0 + i * 2.0)
            for i in range(min(depth, 25))
        )
        asks = tuple(
            OrderBookLevel(price=50001.0 + i * 0.5, size=8.0 + i * 1.5)
            for i in range(min(depth, 25))
        )
        return OrderBookData(
            timestamp=time.time(),
            symbol=symbol,
            bids=bids,
            asks=asks,
        )

    async def get_option_chain(self, underlying: str) -> OptionChainData:
        self._increment("get_option_chain")
        await self._maybe_delay()
        if "get_option_chain" in self._custom_responses:
            resp = self._custom_responses["get_option_chain"]
            return resp(underlying) if callable(resp) else resp
        return self._default_option_chain(underlying)

    async def get_orderbook(self, symbol: str, depth: int = 25) -> OrderBookData:
        self._increment("get_orderbook")
        await self._maybe_delay()
        if "get_orderbook" in self._custom_responses:
            resp = self._custom_responses["get_orderbook"]
            return resp(symbol, depth) if callable(resp) else resp
        return self._default_orderbook(symbol, depth)

    async def get_dvol(self, symbol: str = "BTC-DVOL") -> float:
        self._increment("get_dvol")
        await self._maybe_delay()
        if "get_dvol" in self._custom_responses:
            resp = self._custom_responses["get_dvol"]
            return resp(symbol) if callable(resp) else resp
        return 55.0

    async def submit_limit_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        price: float,
    ) -> OrderResult:
        self._increment("submit_limit_order")
        await self._maybe_delay()
        if "submit_limit_order" in self._custom_responses:
            resp = self._custom_responses["submit_limit_order"]
            return resp(symbol, side, quantity, price) if callable(resp) else resp
        order_id = self._next_order_id()
        result = OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=side,
            order_type="limit",
            quantity=quantity,
            filled_quantity=quantity,
            price=price,
            avg_fill_price=price,
            status="filled",
            timestamp=time.time(),
            slippage_bps=0.0,
            fee=quantity * price * 0.0002,
        )
        self._open_orders.append({
            "order_id": order_id,
            "symbol": symbol,
            "side": side.value,
            "order_type": "limit",
            "quantity": quantity,
            "price": price,
            "status": "filled",
        })
        return result

    async def submit_market_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
    ) -> OrderResult:
        self._increment("submit_market_order")
        await self._maybe_delay()
        if "submit_market_order" in self._custom_responses:
            resp = self._custom_responses["submit_market_order"]
            return resp(symbol, side, quantity) if callable(resp) else resp
        order_id = self._next_order_id()
        fill_price = 50000.5
        result = OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=side,
            order_type="market",
            quantity=quantity,
            filled_quantity=quantity,
            price=fill_price,
            avg_fill_price=fill_price,
            status="filled",
            timestamp=time.time(),
            slippage_bps=1.0,
            fee=quantity * fill_price * 0.0005,
        )
        self._open_orders.append({
            "order_id": order_id,
            "symbol": symbol,
            "side": side.value,
            "order_type": "market",
            "quantity": quantity,
            "status": "filled",
        })
        return result

    async def amend_order(
        self,
        order_id: str,
        symbol: str,
        new_price: Optional[float] = None,
        new_quantity: Optional[float] = None,
    ) -> OrderResult:
        self._increment("amend_order")
        await self._maybe_delay()
        if "amend_order" in self._custom_responses:
            resp = self._custom_responses["amend_order"]
            return resp(order_id, symbol, new_price, new_quantity) if callable(resp) else resp
        return OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=OrderSide.BUY,
            order_type="limit",
            quantity=new_quantity or 1.0,
            filled_quantity=new_quantity or 1.0,
            price=new_price or 50000.0,
            avg_fill_price=new_price or 50000.0,
            status="filled",
            timestamp=time.time(),
        )

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        self._increment("cancel_order")
        await self._maybe_delay()
        if "cancel_order" in self._custom_responses:
            resp = self._custom_responses["cancel_order"]
            return resp(order_id, symbol) if callable(resp) else resp
        self._open_orders = [
            o for o in self._open_orders if o.get("order_id") != order_id
        ]
        return OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=OrderSide.BUY,
            order_type="limit",
            quantity=1.0,
            filled_quantity=0.0,
            price=0.0,
            avg_fill_price=0.0,
            status="cancelled",
            timestamp=time.time(),
        )

    async def cancel_all_orders(
        self,
        instrument_type: Optional[str] = None,
        underlying: Optional[str] = None,
    ) -> Dict[str, Any]:
        self._increment("cancel_all_orders")
        await self._maybe_delay()
        if "cancel_all_orders" in self._custom_responses:
            resp = self._custom_responses["cancel_all_orders"]
            return resp(instrument_type, underlying) if callable(resp) else resp
        count = len(self._open_orders)
        self._open_orders.clear()
        return {"result": "ok", "cancelled_count": count}

    async def get_order_detail(self, order_id: str, symbol: str) -> Dict[str, Any]:
        self._increment("get_order_detail")
        await self._maybe_delay()
        if "get_order_detail" in self._custom_responses:
            resp = self._custom_responses["get_order_detail"]
            return resp(order_id, symbol) if callable(resp) else resp
        return {
            "order_id": order_id,
            "symbol": symbol,
            "status": "filled",
            "side": "buy",
            "order_type": "limit",
            "quantity": "1.0",
            "filled_quantity": "1.0",
            "price": "50000.0",
        }

    async def get_open_orders(
        self,
        instrument_type: Optional[str] = None,
        underlying: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        self._increment("get_open_orders")
        await self._maybe_delay()
        if "get_open_orders" in self._custom_responses:
            resp = self._custom_responses["get_open_orders"]
            return resp(instrument_type, underlying) if callable(resp) else resp
        return list(self._open_orders)

    async def get_positions(self, underlying: str) -> List[PositionData]:
        self._increment("get_positions")
        await self._maybe_delay()
        if "get_positions" in self._custom_responses:
            resp = self._custom_responses["get_positions"]
            return resp(underlying) if callable(resp) else resp
        return list(self._positions)

    async def get_positions_history(
        self,
        instrument_type: Optional[str] = None,
        after: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        self._increment("get_positions_history")
        await self._maybe_delay()
        if "get_positions_history" in self._custom_responses:
            resp = self._custom_responses["get_positions_history"]
            return resp(instrument_type, after, limit) if callable(resp) else resp
        return []

    async def get_account_balance(self) -> AccountBalance:
        self._increment("get_account_balance")
        await self._maybe_delay()
        if "get_account_balance" in self._custom_responses:
            resp = self._custom_responses["get_account_balance"]
            return resp() if callable(resp) else resp
        return self._default_balance

    async def get_account_config(self) -> Dict[str, Any]:
        self._increment("get_account_config")
        await self._maybe_delay()
        if "get_account_config" in self._custom_responses:
            resp = self._custom_responses["get_account_config"]
            return resp() if callable(resp) else resp
        return {
            "uid": "mock-uid",
            "accountMode": "1",
            "positionMode": "long_short_mode",
        }

    async def set_leverage(
        self,
        instrument_id: str,
        leverage: int,
        mgn_mode: str = "cross",
    ) -> Dict[str, Any]:
        self._increment("set_leverage")
        await self._maybe_delay()
        if "set_leverage" in self._custom_responses:
            resp = self._custom_responses["set_leverage"]
            return resp(instrument_id, leverage, mgn_mode) if callable(resp) else resp
        return {"result": "ok", "instrument_id": instrument_id, "leverage": str(leverage)}

    async def transfer_between_accounts(
        self,
        currency: str,
        amount: float,
        from_account: str,
        to_account: str,
    ) -> Dict[str, Any]:
        self._increment("transfer_between_accounts")
        await self._maybe_delay()
        if "transfer_between_accounts" in self._custom_responses:
            resp = self._custom_responses["transfer_between_accounts"]
            return resp(currency, amount, from_account, to_account) if callable(resp) else resp
        return {"result": "ok", "currency": currency, "amount": str(amount)}

    async def get_option_instruments(
        self,
        underlying: str = "BTC-USD",
        instrument_type: str = "OPTION",
    ) -> List[Dict[str, Any]]:
        self._increment("get_option_instruments")
        await self._maybe_delay()
        if "get_option_instruments" in self._custom_responses:
            resp = self._custom_responses["get_option_instruments"]
            return resp(underlying, instrument_type) if callable(resp) else resp
        return [
            {"instrument_id": f"{underlying}-260101-100000-P", "option_type": "put"},
            {"instrument_id": f"{underlying}-260101-100000-C", "option_type": "call"},
        ]

    async def get_option_summary(
        self,
        underlying: str = "BTC-USD",
    ) -> List[Dict[str, Any]]:
        self._increment("get_option_summary")
        await self._maybe_delay()
        if "get_option_summary" in self._custom_responses:
            resp = self._custom_responses["get_option_summary"]
            return resp(underlying) if callable(resp) else resp
        return [{"underlying": underlying, "dvol": 55.0}]

    async def get_funding_rate(self, symbol: str) -> Dict[str, Any]:
        self._increment("get_funding_rate")
        await self._maybe_delay()
        if "get_funding_rate" in self._custom_responses:
            resp = self._custom_responses["get_funding_rate"]
            return resp(symbol) if callable(resp) else resp
        return {"symbol": symbol, "funding_rate": "0.0001", "next_funding_time": str(int(time.time()) + 28800)}

    async def get_mark_price(
        self,
        symbol: str,
        instrument_type: str = "SWAP",
    ) -> Dict[str, Any]:
        self._increment("get_mark_price")
        await self._maybe_delay()
        if "get_mark_price" in self._custom_responses:
            resp = self._custom_responses["get_mark_price"]
            return resp(symbol, instrument_type) if callable(resp) else resp
        return {"symbol": symbol, "mark_price": "50000.0", "instrument_type": instrument_type}

    async def get_ticker(self, symbol: str) -> Dict[str, Any]:
        self._increment("get_ticker")
        await self._maybe_delay()
        if "get_ticker" in self._custom_responses:
            resp = self._custom_responses["get_ticker"]
            return resp(symbol) if callable(resp) else resp
        return {"symbol": symbol, "last": "50000.0", "bid": "49999.0", "ask": "50001.0", "volume_24h": "10000.0"}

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
        self._increment("submit_algo_order")
        await self._maybe_delay()
        if "submit_algo_order" in self._custom_responses:
            resp = self._custom_responses["submit_algo_order"]
            return resp(symbol, side, order_type, quantity, price) if callable(resp) else resp
        order_id = self._next_order_id()
        return OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            filled_quantity=0.0,
            price=price or 0.0,
            avg_fill_price=0.0,
            status="pending",
            timestamp=time.time(),
        )

    async def cancel_algo_order(self, algo_order_ids: List[str]) -> Dict[str, Any]:
        self._increment("cancel_algo_order")
        await self._maybe_delay()
        if "cancel_algo_order" in self._custom_responses:
            resp = self._custom_responses["cancel_algo_order"]
            return resp(algo_order_ids) if callable(resp) else resp
        return {"result": "ok", "cancelled_ids": algo_order_ids}

    async def get_mmp_config(self, underlying: str = "BTC-USD") -> Dict[str, Any]:
        self._increment("get_mmp_config")
        await self._maybe_delay()
        if "get_mmp_config" in self._custom_responses:
            resp = self._custom_responses["get_mmp_config"]
            return resp(underlying) if callable(resp) else resp
        frozen_interval = "1" if self._mmp_frozen else "0"
        return {
            "underlying": underlying,
            "timeInterval": "100",
            "frozenInterval": frozen_interval,
            "qtyLimit": "100",
            "deltaLimit": "500",
        }

    async def set_mmp_config(
        self,
        underlying: str,
        time_interval: int,
        frozen_interval: int,
        qty_limit: str,
        delta_limit: str,
    ) -> Dict[str, Any]:
        self._increment("set_mmp_config")
        await self._maybe_delay()
        if "set_mmp_config" in self._custom_responses:
            resp = self._custom_responses["set_mmp_config"]
            return resp(underlying, time_interval, frozen_interval, qty_limit, delta_limit) if callable(resp) else resp
        return {"result": "ok", "underlying": underlying}

    async def reset_mmp(self, underlying: str = "BTC-USD") -> Dict[str, Any]:
        self._increment("reset_mmp")
        await self._maybe_delay()
        if "reset_mmp" in self._custom_responses:
            resp = self._custom_responses["reset_mmp"]
            return resp(underlying) if callable(resp) else resp
        self._mmp_frozen = False
        return {"result": "ok", "underlying": underlying}

    async def connect(self) -> None:
        self._increment("connect")
        await self._maybe_delay()
        if "connect" in self._custom_responses:
            resp = self._custom_responses["connect"]
            if callable(resp):
                resp()
            return
        self._connected = True

    async def disconnect(self) -> None:
        self._increment("disconnect")
        await self._maybe_delay()
        if "disconnect" in self._custom_responses:
            resp = self._custom_responses["disconnect"]
            if callable(resp):
                resp()
            return
        self._connected = False

    async def subscribe_orderbook(self, symbol: str, depth: int = 25) -> None:
        self._increment("subscribe_orderbook")
        await self._maybe_delay()

    async def subscribe_trades(self, symbol: str) -> None:
        self._increment("subscribe_trades")
        await self._maybe_delay()

    async def subscribe_account(self) -> None:
        self._increment("subscribe_account")
        await self._maybe_delay()

    async def subscribe_positions(self, underlying: str = "BTC-USD") -> None:
        self._increment("subscribe_positions")
        await self._maybe_delay()

    async def subscribe_orders(self, instrument_type: str = "OPTION") -> None:
        self._increment("subscribe_orders")
        await self._maybe_delay()

    async def unsubscribe_orderbook(self, symbol: str) -> None:
        self._increment("unsubscribe_orderbook")
        await self._maybe_delay()

    async def push_ws_message(self, channel: str, data: Any) -> None:
        q = self._ws_queues.get(channel)
        if q is not None:
            await q.put(data)

    def get_ws_queue(self, channel: str) -> asyncio.Queue:
        return self._ws_queues.setdefault(channel, asyncio.Queue())

    @property
    def is_connected(self) -> bool:
        return self._connected