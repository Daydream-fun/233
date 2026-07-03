from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer4_execution.execution_engine import ExecutionEngineV2
from src.layer4_execution.margin_pre_checker import MarginCheckResult
from src.layer4_execution.mmp_status_guard import MMPGuardResult
from src.models.enums import OrderSide
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult


def _make_orderbook():
    bids = tuple(OrderBookLevel(price=50000.0 - i * 0.5, size=10.0) for i in range(5))
    asks = tuple(OrderBookLevel(price=50001.0 + i * 0.5, size=10.0) for i in range(5))
    return OrderBookData(timestamp=time.time(), symbol="BTC-USD", bids=bids, asks=asks)


def _make_filled_result(symbol="BTC-USD", side=OrderSide.BUY):
    return OrderResult(
        order_id="ord1",
        symbol=symbol,
        side=side,
        order_type="market",
        quantity=1.0,
        filled_quantity=1.0,
        price=50000.0,
        avg_fill_price=50000.0,
        status="filled",
        timestamp=time.time(),
    )


def _make_exchange():
    exchange = MagicMock()
    exchange.get_orderbook = AsyncMock(return_value=_make_orderbook())
    exchange.submit_market_order = AsyncMock(return_value=_make_filled_result())
    exchange.submit_limit_order = AsyncMock(return_value=_make_filled_result())
    return exchange


class TestExecutionEngineV2MarginReject:
    @pytest.mark.asyncio
    async def test_margin_exceeded_rejects_order(self):
        margin_checker = MagicMock()
        margin_checker.check_before_order = AsyncMock(
            return_value=MarginCheckResult(
                passed=False,
                current_margin_ratio=0.14,
                max_margin_ratio=0.15,
                estimated_post_ratio=0.16,
            )
        )

        exchange = MagicMock()
        engine = ExecutionEngineV2(
            exchange=exchange,
            margin_checker=margin_checker,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "rejected"
        exchange.get_orderbook.assert_not_called()

    @pytest.mark.asyncio
    async def test_margin_passes_proceeds(self):
        margin_checker = MagicMock()
        margin_checker.check_before_order = AsyncMock(
            return_value=MarginCheckResult(
                passed=True,
                current_margin_ratio=0.10,
                max_margin_ratio=0.15,
                estimated_post_ratio=0.12,
            )
        )

        engine = ExecutionEngineV2(
            exchange=_make_exchange(),
            margin_checker=margin_checker,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"


class TestExecutionEngineV2MMPReject:
    @pytest.mark.asyncio
    async def test_mmp_frozen_reset_fails_rejects(self):
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock(
            return_value=MMPGuardResult(
                frozen=True, reset_attempted=True, reset_succeeded=False
            )
        )

        exchange = MagicMock()
        engine = ExecutionEngineV2(
            exchange=exchange,
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "rejected"

    @pytest.mark.asyncio
    async def test_mmp_frozen_reset_succeeds_proceeds(self):
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock(
            return_value=MMPGuardResult(
                frozen=True, reset_attempted=True, reset_succeeded=True
            )
        )

        engine = ExecutionEngineV2(
            exchange=_make_exchange(),
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"

    @pytest.mark.asyncio
    async def test_mmp_not_frozen_proceeds(self):
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock(
            return_value=MMPGuardResult(
                frozen=False, reset_attempted=False, reset_succeeded=False
            )
        )

        engine = ExecutionEngineV2(
            exchange=_make_exchange(),
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"


class TestExecutionEngineV2TriplePrecheck:
    @pytest.mark.asyncio
    async def test_all_prechecks_pass(self):
        margin_checker = MagicMock()
        margin_checker.check_before_order = AsyncMock(
            return_value=MarginCheckResult(
                passed=True,
                current_margin_ratio=0.10,
                max_margin_ratio=0.15,
                estimated_post_ratio=0.12,
            )
        )
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock(
            return_value=MMPGuardResult(
                frozen=False, reset_attempted=False, reset_succeeded=False
            )
        )

        engine = ExecutionEngineV2(
            exchange=_make_exchange(),
            margin_checker=margin_checker,
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"

    @pytest.mark.asyncio
    async def test_margin_reject_before_mmp_check(self):
        margin_checker = MagicMock()
        margin_checker.check_before_order = AsyncMock(
            return_value=MarginCheckResult(
                passed=False,
                current_margin_ratio=0.14,
                max_margin_ratio=0.15,
                estimated_post_ratio=0.16,
            )
        )
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock()

        exchange = MagicMock()
        engine = ExecutionEngineV2(
            exchange=exchange,
            margin_checker=margin_checker,
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "rejected"
        mmp_guard.ensure_unfrozen_or_reset.assert_not_called()

    @pytest.mark.asyncio
    async def test_margin_passes_mmp_rejects(self):
        margin_checker = MagicMock()
        margin_checker.check_before_order = AsyncMock(
            return_value=MarginCheckResult(
                passed=True,
                current_margin_ratio=0.10,
                max_margin_ratio=0.15,
                estimated_post_ratio=0.12,
            )
        )
        mmp_guard = MagicMock()
        mmp_guard.ensure_unfrozen_or_reset = AsyncMock(
            return_value=MMPGuardResult(
                frozen=True, reset_attempted=True, reset_succeeded=False
            )
        )

        exchange = MagicMock()
        engine = ExecutionEngineV2(
            exchange=exchange,
            margin_checker=margin_checker,
            mmp_guard=mmp_guard,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "rejected"

    @pytest.mark.asyncio
    async def test_no_precheckers_proceeds(self):
        engine = ExecutionEngineV2(
            exchange=_make_exchange(),
            margin_checker=None,
            mmp_guard=None,
        )
        await engine.start()

        result = await engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        assert result.status == "filled"