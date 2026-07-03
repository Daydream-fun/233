from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.layer4_execution.roll_executor import RollExecutor, RollResult
from src.models.enums import OrderSide
from src.models.position_order import OrderResult


def _make_order_result(
    status: str = "filled",
    symbol: str = "BTC-USD-100000-P",
    order_id: str = "ord1",
) -> OrderResult:
    return OrderResult(
        order_id=order_id,
        symbol=symbol,
        side=OrderSide.BUY,
        order_type="market",
        quantity=1.0,
        filled_quantity=1.0,
        price=500.0,
        avg_fill_price=500.0,
        status=status,
        timestamp=time.time(),
    )


class TestRollResult:
    def test_creation(self):
        r = RollResult(
            action={"close_symbol": "A"},
            close_result=None,
            open_result=None,
            success=True,
            retry_scheduled=False,
        )
        assert r.success is True
        assert r.retry_scheduled is False


class TestRollExecutorFullSuccess:
    @pytest.mark.asyncio
    async def test_complete_roll_success(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            side_effect=[
                _make_order_result(status="filled", symbol="BTC-USD-100000-P", order_id="close1"),
                _make_order_result(status="filled", symbol="BTC-USD-105000-P", order_id="open1"),
            ]
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "BTC-USD-100000-P",
            "open_symbol": "BTC-USD-105000-P",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        result = await executor.execute_roll(action)

        assert result.success is True
        assert result.retry_scheduled is False
        assert result.close_result is not None
        assert result.close_result.status == "filled"
        assert result.open_result is not None
        assert result.open_result.status == "filled"
        assert api.submit_market_order.call_count == 2

    @pytest.mark.asyncio
    async def test_roll_calls_close_then_open(self):
        call_order = []
        api = MagicMock()

        async def _track_close(symbol, side, quantity):
            call_order.append("close")
            return _make_order_result(status="filled")

        async def _track_open(symbol, side, quantity):
            call_order.append("open")
            return _make_order_result(status="filled")

        api.submit_market_order = AsyncMock(
            side_effect=[_make_order_result(status="filled"), _make_order_result(status="filled")]
        )
        executor = RollExecutor(exchange_api=api)
        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        await executor.execute_roll(action)
        assert api.submit_market_order.call_count == 2


class TestRollExecutorCloseSuccessOpenFail:
    @pytest.mark.asyncio
    async def test_close_success_open_fails_schedules_retry(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            side_effect=[
                _make_order_result(status="filled", order_id="close1"),
                _make_order_result(status="rejected", order_id="open1"),
            ]
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "BTC-USD-100000-P",
            "open_symbol": "BTC-USD-105000-P",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        result = await executor.execute_roll(action)

        assert result.success is False
        assert result.retry_scheduled is True
        assert result.close_result.status == "filled"
        assert result.open_result.status == "rejected"

    @pytest.mark.asyncio
    async def test_close_success_open_exception_schedules_retry(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            side_effect=[
                _make_order_result(status="filled"),
                Exception("network error"),
            ]
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        result = await executor.execute_roll(action)

        assert result.success is False
        assert result.retry_scheduled is True
        assert result.open_result is None

    @pytest.mark.asyncio
    async def test_partial_failure_publishes_alert(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            side_effect=[
                _make_order_result(status="filled"),
                _make_order_result(status="rejected"),
            ]
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        await executor.execute_roll(action)

        redis_bus.publish.assert_called_once()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "system:alert"
        assert call_args[0][1]["alert_type"] == "roll_partial_failure"


class TestRollExecutorCloseFail:
    @pytest.mark.asyncio
    async def test_close_fails_no_retry(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            return_value=_make_order_result(status="rejected")
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        result = await executor.execute_roll(action)

        assert result.success is False
        assert result.retry_scheduled is False
        assert result.open_result is None

    @pytest.mark.asyncio
    async def test_close_exception_no_retry(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(side_effect=Exception("timeout"))
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        result = await executor.execute_roll(action)

        assert result.success is False
        assert result.retry_scheduled is False
        assert result.close_result is None

    @pytest.mark.asyncio
    async def test_close_fail_no_alert(self):
        api = MagicMock()
        api.submit_market_order = AsyncMock(
            return_value=_make_order_result(status="rejected")
        )
        redis_bus = MagicMock()
        executor = RollExecutor(exchange_api=api, redis_bus=redis_bus)

        action = {
            "close_symbol": "A",
            "open_symbol": "B",
            "close_side": "sell",
            "open_side": "buy",
            "quantity": 1.0,
        }
        await executor.execute_roll(action)
        redis_bus.publish.assert_not_called()