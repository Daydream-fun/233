from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.layer4_execution.margin_pre_checker import MarginCheckResult, MarginPreChecker
from src.models.position_order import AccountBalance


def _make_balance(
    total_equity: float = 100000.0,
    used_margin: float = 10000.0,
    margin_ratio: float = 0.10,
) -> AccountBalance:
    return AccountBalance(
        timestamp=time.time(),
        total_equity=total_equity,
        available_margin=total_equity - used_margin,
        used_margin=used_margin,
        unrealized_pnl=0.0,
        margin_ratio=margin_ratio,
    )


class TestMarginCheckResult:
    def test_creation(self):
        r = MarginCheckResult(
            passed=True,
            current_margin_ratio=0.10,
            max_margin_ratio=0.15,
            estimated_post_ratio=0.12,
        )
        assert r.passed is True
        assert r.current_margin_ratio == 0.10
        assert r.max_margin_ratio == 0.15
        assert r.estimated_post_ratio == 0.12


class TestMarginPreCheckerPass:
    @pytest.mark.asyncio
    async def test_order_passes_within_limit(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=2000.0)
        assert result.passed is True
        assert result.estimated_post_ratio == pytest.approx(0.12, abs=0.001)

    @pytest.mark.asyncio
    async def test_order_passes_at_boundary(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=13000.0, margin_ratio=0.13)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=2000.0)
        assert result.passed is True
        assert result.estimated_post_ratio == pytest.approx(0.15, abs=0.001)


class TestMarginPreCheckerReject:
    @pytest.mark.asyncio
    async def test_order_rejected_exceeds_limit(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=14000.0, margin_ratio=0.14)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=2000.0)
        assert result.passed is False
        assert result.estimated_post_ratio == pytest.approx(0.16, abs=0.001)

    @pytest.mark.asyncio
    async def test_order_rejected_large_impact(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=10000.0)
        assert result.passed is False
        assert result.estimated_post_ratio == pytest.approx(0.20, abs=0.001)


class TestMarginPreCheckerCache:
    @pytest.mark.asyncio
    async def test_cache_within_ttl(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        await checker.check_before_order(estimated_margin_impact=1000.0)
        await checker.check_before_order(estimated_margin_impact=1000.0)
        assert api.get_account_balance.call_count == 1

    @pytest.mark.asyncio
    async def test_cache_expired_calls_again(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        await checker.check_before_order(estimated_margin_impact=1000.0)
        checker._cache_timestamp = time.time() - 31.0
        await checker.check_before_order(estimated_margin_impact=1000.0)
        assert api.get_account_balance.call_count == 2


class TestMarginPreCheckerEdgeCases:
    @pytest.mark.asyncio
    async def test_zero_equity(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=0.0, used_margin=0.0, margin_ratio=0.0)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=1000.0)
        assert result.passed is False
        assert result.estimated_post_ratio == float("inf")

    @pytest.mark.asyncio
    async def test_zero_equity_zero_impact(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=0.0, used_margin=0.0, margin_ratio=0.0)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=0.0)
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_api_failure_returns_cached(self):
        api = MagicMock()
        balance = _make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        api.get_account_balance = AsyncMock(return_value=balance)
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        await checker.check_before_order(estimated_margin_impact=1000.0)
        api.get_account_balance = AsyncMock(side_effect=Exception("timeout"))
        checker._cache_timestamp = time.time() - 31.0
        result = await checker.check_before_order(estimated_margin_impact=1000.0)
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_exactly_at_15_percent(self):
        api = MagicMock()
        api.get_account_balance = AsyncMock(
            return_value=_make_balance(total_equity=100000.0, used_margin=10000.0, margin_ratio=0.10)
        )
        checker = MarginPreChecker(exchange_api=api, max_margin_ratio=0.15)
        result = await checker.check_before_order(estimated_margin_impact=5000.0)
        assert result.passed is True
        assert result.estimated_post_ratio == pytest.approx(0.15, abs=0.001)