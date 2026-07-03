from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

import structlog

from src.models.enums import OrderSide
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult, PositionData

logger = structlog.get_logger(__name__)


class IExchangeAdapter:
    async def submit_limit_order(
        self, symbol: str, side: OrderSide, quantity: float, price: float
    ) -> OrderResult:
        raise NotImplementedError

    async def submit_market_order(
        self, symbol: str, side: OrderSide, quantity: float
    ) -> OrderResult:
        raise NotImplementedError

    async def amend_order(
        self,
        order_id: str,
        symbol: str,
        new_price: Optional[float] = None,
        new_quantity: Optional[float] = None,
    ) -> OrderResult:
        raise NotImplementedError

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        raise NotImplementedError

    async def get_orderbook(self, symbol: str, depth: int = 25) -> OrderBookData:
        raise NotImplementedError

    async def get_positions(self, underlying: str = "") -> List[PositionData]:
        raise NotImplementedError


class DryRunExchange(IExchangeAdapter):
    def __init__(self) -> None:
        self._orders: Dict[str, Dict[str, Any]] = {}
        self._next_id = 1
        self._orderbooks: Dict[str, OrderBookData] = {}
        self._positions: List[PositionData] = []

    def set_orderbook(self, symbol: str, ob: OrderBookData) -> None:
        self._orderbooks[symbol] = ob

    def _gen_id(self) -> str:
        oid = f"dry-{self._next_id:06d}"
        self._next_id += 1
        return oid

    async def submit_limit_order(
        self, symbol: str, side: OrderSide, quantity: float, price: float
    ) -> OrderResult:
        order_id = self._gen_id()
        ob = self._orderbooks.get(symbol)
        filled = False

        if ob and ob.bids and ob.asks:
            if side == OrderSide.BUY and price >= ob.asks[0].price:
                filled = True
            elif side == OrderSide.SELL and price <= ob.bids[0].price:
                filled = True

        if filled:
            fill_price = ob.asks[0].price if side == OrderSide.BUY else ob.bids[0].price
            result = OrderResult(
                order_id=order_id,
                symbol=symbol,
                side=side,
                order_type="limit",
                quantity=quantity,
                filled_quantity=quantity,
                price=price,
                avg_fill_price=fill_price,
                status="filled",
                timestamp=time.time(),
            )
            logger.info("dry_run.limit_filled", order_id=order_id, symbol=symbol, side=side.value, price=fill_price)
        else:
            self._orders[order_id] = {
                "symbol": symbol,
                "side": side,
                "quantity": quantity,
                "price": price,
                "filled_quantity": 0.0,
                "status": "pending",
                "created_at": time.time(),
            }
            result = OrderResult(
                order_id=order_id,
                symbol=symbol,
                side=side,
                order_type="limit",
                quantity=quantity,
                filled_quantity=0.0,
                price=price,
                avg_fill_price=0.0,
                status="pending",
                timestamp=time.time(),
            )
            logger.info("dry_run.limit_pending", order_id=order_id, symbol=symbol, side=side.value, price=price)

        return result

    async def submit_market_order(
        self, symbol: str, side: OrderSide, quantity: float
    ) -> OrderResult:
        order_id = self._gen_id()
        ob = self._orderbooks.get(symbol)
        fill_price = 0.0

        if ob and ob.asks and side == OrderSide.BUY:
            fill_price = ob.asks[0].price
        elif ob and ob.bids and side == OrderSide.SELL:
            fill_price = ob.bids[0].price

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
        )
        logger.info("dry_run.market_filled", order_id=order_id, symbol=symbol, side=side.value, price=fill_price)
        return result

    async def amend_order(
        self,
        order_id: str,
        symbol: str,
        new_price: Optional[float] = None,
        new_quantity: Optional[float] = None,
    ) -> OrderResult:
        order = self._orders.get(order_id)
        if order is None:
            return OrderResult(order_id=order_id, symbol=symbol, status="rejected", timestamp=time.time())

        if new_price is not None:
            order["price"] = new_price
        if new_quantity is not None:
            order["quantity"] = new_quantity

        ob = self._orderbooks.get(symbol)
        side = order["side"]
        price = order["price"]
        quantity = order["quantity"]

        if ob and ob.bids and ob.asks:
            if side == OrderSide.BUY and price >= ob.asks[0].price:
                fill_price = ob.asks[0].price
                del self._orders[order_id]
                return OrderResult(
                    order_id=order_id,
                    symbol=symbol,
                    side=side,
                    order_type="limit",
                    quantity=quantity,
                    filled_quantity=quantity,
                    price=price,
                    avg_fill_price=fill_price,
                    status="filled",
                    timestamp=time.time(),
                )
            elif side == OrderSide.SELL and price <= ob.bids[0].price:
                fill_price = ob.bids[0].price
                del self._orders[order_id]
                return OrderResult(
                    order_id=order_id,
                    symbol=symbol,
                    side=side,
                    order_type="limit",
                    quantity=quantity,
                    filled_quantity=quantity,
                    price=price,
                    avg_fill_price=fill_price,
                    status="filled",
                    timestamp=time.time(),
                )

        return OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=side,
            order_type="limit",
            quantity=quantity,
            filled_quantity=order.get("filled_quantity", 0.0),
            price=price,
            avg_fill_price=0.0,
            status="pending",
            timestamp=time.time(),
        )

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        order = self._orders.pop(order_id, None)
        if order is None:
            return OrderResult(order_id=order_id, symbol=symbol, status="rejected", timestamp=time.time())
        return OrderResult(
            order_id=order_id,
            symbol=symbol,
            side=order["side"],
            order_type="limit",
            quantity=order["quantity"],
            filled_quantity=order.get("filled_quantity", 0.0),
            price=order["price"],
            avg_fill_price=0.0,
            status="cancelled",
            timestamp=time.time(),
        )

    async def get_orderbook(self, symbol: str, depth: int = 25) -> OrderBookData:
        return self._orderbooks.get(symbol, OrderBookData(timestamp=time.time(), symbol=symbol))

    async def get_positions(self, underlying: str = "") -> List[PositionData]:
        return list(self._positions)