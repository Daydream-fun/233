from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.layer4_execution.mmp_status_guard import MMPGuardResult, MMPStatusGuard


class TestMMPGuardResult:
    def test_not_frozen(self):
        r = MMPGuardResult(frozen=False, reset_attempted=False, reset_succeeded=False)
        assert r.frozen is False
        assert r.reset_attempted is False
        assert r.reset_succeeded is False

    def test_frozen_reset_succeeded(self):
        r = MMPGuardResult(frozen=True, reset_attempted=True, reset_succeeded=True)
        assert r.frozen is True
        assert r.reset_succeeded is True

    def test_frozen_reset_failed(self):
        r = MMPGuardResult(frozen=True, reset_attempted=True, reset_succeeded=False)
        assert r.reset_succeeded is False


class TestMMPStatusGuardNotFrozen:
    @pytest.mark.asyncio
    async def test_not_frozen_passes_through(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 0})
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("BTC-USD")
        assert result.frozen is False
        assert result.reset_attempted is False
        assert result.reset_succeeded is False

    @pytest.mark.asyncio
    async def test_is_frozen_returns_false(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 0})
        guard = MMPStatusGuard(exchange_api=api)
        assert await guard.is_frozen("BTC-USD") is False

    @pytest.mark.asyncio
    async def test_is_frozen_string_zero(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": "0"})
        guard = MMPStatusGuard(exchange_api=api)
        assert await guard.is_frozen("BTC-USD") is False


class TestMMPStatusGuardFrozenResetSucceeds:
    @pytest.mark.asyncio
    async def test_frozen_auto_reset_succeeds(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 5})
        api.reset_mmp = AsyncMock(return_value={})
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("BTC-USD")
        assert result.frozen is True
        assert result.reset_attempted is True
        assert result.reset_succeeded is True
        api.reset_mmp.assert_called_once_with("BTC-USD")

    @pytest.mark.asyncio
    async def test_frozen_string_interval(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": "10"})
        api.reset_mmp = AsyncMock(return_value={})
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("BTC-USD")
        assert result.frozen is True
        assert result.reset_succeeded is True

    @pytest.mark.asyncio
    async def test_is_frozen_returns_true(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 5})
        guard = MMPStatusGuard(exchange_api=api)
        assert await guard.is_frozen("BTC-USD") is True


class TestMMPStatusGuardFrozenResetFails:
    @pytest.mark.asyncio
    async def test_frozen_reset_fails(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 5})
        api.reset_mmp = AsyncMock(side_effect=Exception("reset failed"))
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("BTC-USD")
        assert result.frozen is True
        assert result.reset_attempted is True
        assert result.reset_succeeded is False

    @pytest.mark.asyncio
    async def test_get_config_exception_assumes_frozen(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(side_effect=Exception("network error"))
        guard = MMPStatusGuard(exchange_api=api)
        frozen = await guard.is_frozen("BTC-USD")
        assert frozen is True

    @pytest.mark.asyncio
    async def test_config_exception_tries_reset(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(side_effect=Exception("network error"))
        api.reset_mmp = AsyncMock(return_value={})
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("BTC-USD")
        assert result.frozen is True
        assert result.reset_attempted is True
        assert result.reset_succeeded is True

    @pytest.mark.asyncio
    async def test_custom_underlying(self):
        api = MagicMock()
        api.get_mmp_config = AsyncMock(return_value={"frozenInterval": 0})
        guard = MMPStatusGuard(exchange_api=api)
        result = await guard.ensure_unfrozen_or_reset("ETH-USD")
        assert result.frozen is False
        api.get_mmp_config.assert_called_once_with("ETH-USD")