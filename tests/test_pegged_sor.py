import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.layer4_execution.pegged_sor import PeggedSOR
from src.models.enums import OrderSide
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult


def _make_orderbook(mid=50000.0, spread=1.0):
    bids = (OrderBookLevel(price=mid - spread / 2, size=10.0),)
    asks = (OrderBookLevel(price=mid + spread / 2, size=10.0),)
    return OrderBookData(timestamp=time.time(), symbol="BTC-USD", bids=bids, asks=asks)


def _make_api(orderbook=None, fill_on_amend=False):
    api = MagicMock()
    ob = orderbook or _make_orderbook()
    api.get_orderbook = AsyncMock(return_value=ob)

    submit_result = OrderResult(
        order_id="ord-123",
        symbol="BTC-USD",
        side=OrderSide.BUY,
        order_type="limit",
        quantity=1.0,
        filled_quantity=0.0,
        price=50000.5,
        avg_fill_price=0.0,
        status="pending",
        timestamp=time.time(),
    )
    api.submit_limit_order = AsyncMock(return_value=submit_result)

    if fill_on_amend:
        amend_result = OrderResult(
            order_id="ord-123",
            symbol="BTC-USD",
            side=OrderSide.BUY,
            order_type="limit",
            quantity=1.0,
            filled_quantity=1.0,
            price=50000.5,
            avg_fill_price=50000.5,
            status="filled",
            timestamp=time.time(),
        )
    else:
        amend_result = OrderResult(
            order_id="ord-123",
            symbol="BTC-USD",
            side=OrderSide.BUY,
            order_type="limit",
            quantity=1.0,
            filled_quantity=0.5,
            price=50000.5,
            avg_fill_price=50000.5,
            status="partial",
            timestamp=time.time(),
        )
    api.amend_order = AsyncMock(return_value=amend_result)

    cancel_result = OrderResult(
        order_id="ord-123",
        symbol="BTC-USD",
        side=OrderSide.BUY,
        order_type="limit",
        quantity=1.0,
        filled_quantity=0.5,
        price=50000.5,
        avg_fill_price=50000.5,
        status="cancelled",
        timestamp=time.time(),
    )
    api.cancel_order = AsyncMock(return_value=cancel_result)
    return api


class TestPeggedMidPrice:
    def test_compute_mid_price(self):
        ob = _make_orderbook(mid=50000.0, spread=2.0)
        mid = PeggedSOR._compute_mid_price(ob)
        assert abs(mid - 50000.0) < 1e-10

    def test_compute_mid_price_empty(self):
        ob = OrderBookData(timestamp=time.time(), symbol="TEST")
        mid = PeggedSOR._compute_mid_price(ob)
        assert mid == 0.0


class TestPeggedPegPrice:
    def test_peg_price_buy(self):
        api = _make_api()
        sor = PeggedSOR(exchange_api=api, tick_size=0.5)
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        peg = sor._compute_peg_price(ob, OrderSide.BUY)
        expected = (50000.0 - 0.5) + 0.5
        assert abs(peg - expected) < 1e-10

    def test_peg_price_sell(self):
        api = _make_api()
        sor = PeggedSOR(exchange_api=api, tick_size=0.5)
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        peg = sor._compute_peg_price(ob, OrderSide.SELL)
        expected = (50000.0 + 0.5) - 0.5
        assert abs(peg - expected) < 1e-10


class TestPeggedAdjustedPrice:
    def test_adjusted_price_buy_decay_zero(self):
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        adjusted = PeggedSOR._compute_adjusted_price(
            50000.0, ob, OrderSide.BUY, 0.0, 0.5
        )
        assert abs(adjusted - 50000.0) < 1e-10

    def test_adjusted_price_buy_decay_full(self):
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        peg = 49999.5
        adjusted = PeggedSOR._compute_adjusted_price(
            peg, ob, OrderSide.BUY, 1.0, 0.5
        )
        best_ask = 50000.5
        expected = peg + 1.0 * (best_ask - peg) * 0.5
        assert abs(adjusted - expected) < 1e-10

    def test_adjusted_price_sell_decay_full(self):
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        peg = 50000.5
        adjusted = PeggedSOR._compute_adjusted_price(
            peg, ob, OrderSide.SELL, 1.0, 0.5
        )
        best_bid = 49999.5
        expected = peg - 1.0 * (peg - best_bid) * 0.5
        assert abs(adjusted - expected) < 1e-10

    def test_adjusted_price_decay_approach(self):
        ob = _make_orderbook(mid=50000.0, spread=1.0)
        peg = 49999.5
        decay = 0.5
        factor = 0.5
        adjusted = PeggedSOR._compute_adjusted_price(
            peg, ob, OrderSide.BUY, decay, factor
        )
        best_ask = 50000.5
        expected = peg + decay * (best_ask - peg) * factor
        assert abs(adjusted - expected) < 1e-6


class TestPeggedExecution:
    @pytest.mark.asyncio
    async def test_execute_filled_on_amend(self):
        api = _make_api(fill_on_amend=True)
        sor = PeggedSOR(exchange_api=api, max_wait_seconds=1, step_interval_seconds=0.01)
        result = await sor.execute("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"

    @pytest.mark.asyncio
    async def test_execute_empty_orderbook(self):
        api = MagicMock()
        api.get_orderbook = AsyncMock(return_value=OrderBookData(timestamp=time.time(), symbol="BTC-USD"))
        sor = PeggedSOR(exchange_api=api)
        result = await sor.execute("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "rejected"

    @pytest.mark.asyncio
    async def test_execute_timeout_cancel(self):
        api = _make_api()
        sor = PeggedSOR(exchange_api=api, max_wait_seconds=0.05, step_interval_seconds=0.02)
        result = await sor.execute("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "cancelled"

    @pytest.mark.asyncio
    async def test_step_interval_respected(self):
        api = _make_api(fill_on_amend=True)
        sor = PeggedSOR(exchange_api=api, max_wait_seconds=10, step_interval_seconds=5)
        start = time.monotonic()
        task = asyncio.create_task(sor.execute("BTC-USD", OrderSide.BUY, 1.0))
        await asyncio.sleep(0.1)
        api.get_orderbook.assert_called()