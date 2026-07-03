import asyncio
import time
from typing import Optional

import structlog

from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
from src.models.enums import OrderSide
from src.models.market_data import OrderBookData
from src.models.position_order import OrderResult

logger = structlog.get_logger(__name__)


class PeggedSOR:

    def __init__(
        self,
        exchange_api=None,
        exchange=None,
        max_wait_seconds: int = 300,
        step_interval_seconds: int = 5,
        decay_approach_factor: float = 0.5,
        tick_size: float = 0.5,
    ) -> None:
        self._api = exchange or exchange_api
        self._max_wait_seconds = max_wait_seconds
        self._step_interval_seconds = step_interval_seconds
        self._decay_approach_factor = decay_approach_factor
        self._tick_size = tick_size

    @staticmethod
    def _compute_mid_price(ob: OrderBookData) -> float:
        if not ob.bids or not ob.asks:
            return 0.0
        best_bid = ob.bids[0].price
        best_ask = ob.asks[0].price
        return (best_bid + best_ask) / 2.0

    def _compute_peg_price(self, ob: OrderBookData, side: OrderSide) -> float:
        if not ob.bids or not ob.asks:
            return 0.0
        best_bid = ob.bids[0].price
        best_ask = ob.asks[0].price
        if side == OrderSide.BUY:
            peg = best_bid + self._tick_size
        else:
            peg = best_ask - self._tick_size
        return peg

    @staticmethod
    def _compute_adjusted_price(
        peg_price: float,
        ob: OrderBookData,
        side: OrderSide,
        decay_factor: float,
        decay_approach_factor: float,
    ) -> float:
        if not ob.bids or not ob.asks:
            return peg_price
        best_bid = ob.bids[0].price
        best_ask = ob.asks[0].price
        if side == OrderSide.BUY:
            adjusted = peg_price + decay_factor * (best_ask - peg_price) * decay_approach_factor
        else:
            adjusted = peg_price - decay_factor * (peg_price - best_bid) * decay_approach_factor
        return adjusted

    async def execute(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
    ) -> OrderResult:
        ob = await self._api.get_orderbook(symbol)
        if not ob.bids or not ob.asks:
            logger.error("pegged_sor.empty_orderbook", symbol=symbol)
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

        peg_price = self._compute_peg_price(ob, side)
        if peg_price <= 0.0:
            logger.error("pegged_sor.invalid_peg_price", symbol=symbol, side=side.value)
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

        order_result = await self._api.submit_limit_order(symbol, side, quantity, peg_price)
        if order_result.status == "rejected":
            logger.warning("pegged_sor.initial_order_rejected", symbol=symbol, order_id=order_result.order_id)
            return order_result

        order_id = order_result.order_id
        start_time = time.monotonic()
        logger.info(
            "pegged_sor.order_submitted",
            symbol=symbol,
            side=side.value,
            peg_price=peg_price,
            order_id=order_id,
        )

        while True:
            await asyncio.sleep(self._step_interval_seconds)
            elapsed = time.monotonic() - start_time

            if elapsed >= self._max_wait_seconds:
                cancel_result = await self._api.cancel_order(order_id, symbol)
                logger.warning(
                    "pegged_sor.timeout_cancel",
                    symbol=symbol,
                    order_id=order_id,
                    elapsed=round(elapsed, 2),
                )
                return OrderResult(
                    order_id=order_id,
                    symbol=symbol,
                    side=side,
                    order_type="limit",
                    quantity=quantity,
                    filled_quantity=cancel_result.filled_quantity,
                    price=peg_price,
                    avg_fill_price=cancel_result.avg_fill_price,
                    status="cancelled",
                    timestamp=time.time(),
                )

            ob = await self._api.get_orderbook(symbol)
            if not ob.bids or not ob.asks:
                logger.debug("pegged_sor.stale_ob_skip", symbol=symbol)
                continue

            decay_factor = min(elapsed / self._max_wait_seconds, 1.0)
            adjusted_price = self._compute_adjusted_price(
                peg_price, ob, side, decay_factor, self._decay_approach_factor,
            )

            amend_result = await self._api.amend_order(order_id, symbol, new_price=adjusted_price)
            if amend_result.status == "rejected":
                logger.warning("pegged_sor.amend_rejected", symbol=symbol, order_id=order_id, new_price=adjusted_price)
                continue

            if amend_result.status == "filled":
                logger.info(
                    "pegged_sor.filled",
                    symbol=symbol,
                    order_id=order_id,
                    avg_fill_price=amend_result.avg_fill_price,
                    elapsed=round(elapsed, 2),
                )
                return amend_result

            if amend_result.filled_quantity >= quantity:
                logger.info(
                    "pegged_sor.fully_filled",
                    symbol=symbol,
                    order_id=order_id,
                    filled_quantity=amend_result.filled_quantity,
                )
                return amend_result

            logger.debug(
                "pegged_sor.amend_cycle",
                symbol=symbol,
                order_id=order_id,
                decay_factor=round(decay_factor, 4),
                adjusted_price=adjusted_price,
                filled_quantity=amend_result.filled_quantity,
                elapsed=round(elapsed, 2),
            )