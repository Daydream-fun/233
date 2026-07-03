from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer4_execution.execution_engine import _OrderCache, ExecutionEngineV2
from src.models.enums import OrderSide, ExecutionMode
from src.models.position_order import OrderResult


class TestOrderCacheRecoverPending:

    def _make_temp_db(self, tmpdir):
        return os.path.join(tmpdir, "order_cache_test.db")

    def test_recover_pending_returns_undispatched_below_max_retries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})
            cache.cache_order({"symbol": "B", "side": "sell", "quantity": 2.0})
            cache.cache_order({"symbol": "C", "side": "buy", "quantity": 3.0})

            cache.increment_retry(1)
            cache.increment_retry(1)
            cache.increment_retry(2)

            result = cache.recover_pending(max_retries=3)

            ids = [r["id"] for r in result]
            assert 1 in ids
            assert 2 in ids
            assert 3 in ids

    def test_recover_pending_excludes_exceeded_retries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})
            cache.cache_order({"symbol": "B", "side": "sell", "quantity": 2.0})

            for _ in range(3):
                cache.increment_retry(1)

            result = cache.recover_pending(max_retries=3)

            ids = [r["id"] for r in result]
            assert 1 not in ids
            assert 2 in ids

    def test_recover_pending_excludes_dispatched(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})
            cache.cache_order({"symbol": "B", "side": "sell", "quantity": 2.0})

            cache.mark_dispatched(1)

            result = cache.recover_pending(max_retries=3)

            ids = [r["id"] for r in result]
            assert 1 not in ids
            assert 2 in ids

    def test_recover_pending_empty_when_all_dispatched(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})
            cache.mark_dispatched(1)

            result = cache.recover_pending(max_retries=3)
            assert result == []

    def test_recover_pending_empty_when_no_orders(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            result = cache.recover_pending(max_retries=3)
            assert result == []

    def test_recover_pending_max_retries_zero(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = self._make_temp_db(tmpdir)
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})

            result = cache.recover_pending(max_retries=0)
            assert result == []


class TestExecutionEngineV2AuditLog:

    @pytest.mark.asyncio
    async def test_audit_log_on_order_placement(self):
        mock_exchange = MagicMock()
        mock_exchange.get_orderbook = AsyncMock(return_value=MagicMock(
            bids=[MagicMock(price=100.0, size=1.0)],
            asks=[MagicMock(price=101.0, size=1.0)],
        ))
        mock_exchange.submit_market_order = AsyncMock(return_value=OrderResult(
            symbol="BTC-USD-100000-P",
            side=OrderSide.BUY,
            status="filled",
            filled_quantity=1.0,
            avg_fill_price=100.0,
            timestamp=time.time(),
        ))

        mock_audit = MagicMock()

        with patch("src.layer4_execution.position_tracker.PositionTracker") as mock_pt_cls, \
             patch("src.layer4_execution.theta_gamma_cut.ThetaGammaCut") as mock_tg_cls, \
             patch("src.layer4_execution.doom_hedge.DoomHedge") as mock_dh_cls, \
             patch("src.layer4_execution.obi_sniper.OBISniperMode") as mock_obi_cls, \
             patch("src.layer4_execution.pegged_sor.PeggedSOR") as mock_sor_cls:

            mock_obi = MagicMock()
            mock_obi.update_orderbook.return_value = MagicMock(obi=0.5)
            mock_obi.get_execution_mode.return_value = ExecutionMode.SNIPER
            mock_obi_cls.return_value = mock_obi

            mock_sor = MagicMock()
            mock_sor_cls.return_value = mock_sor

            mock_pt = MagicMock()
            mock_pt.net_delta = 0.0
            mock_pt.get_positions_list.return_value = []
            mock_pt.get_snapshot.return_value = {}
            mock_pt_cls.return_value = mock_pt

            mock_tg = MagicMock()
            mock_tg_cls.return_value = mock_tg

            mock_dh = MagicMock()
            mock_dh_cls.return_value = mock_dh

            engine = ExecutionEngineV2(
                exchange=mock_exchange,
                redis_bus=MagicMock(),
                dry_run=True,
            )
            engine._audit_logger = mock_audit
            engine._running = True

            await engine.execute_order("BTC-USD-100000-P", OrderSide.BUY, 1.0)

            mock_audit.info.assert_called()
            call_events = [c[0][0] for c in mock_audit.info.call_args_list]
            assert any("order_placed" in e for e in call_events)

    @pytest.mark.asyncio
    async def test_audit_log_on_mmp_reset(self):
        mock_exchange = MagicMock()
        mock_audit = MagicMock()

        mock_mmp_guard = MagicMock()
        from src.layer4_execution.mmp_status_guard import MMPGuardResult
        mock_mmp_guard.ensure_unfrozen_or_reset = AsyncMock(return_value=MMPGuardResult(
            frozen=True, reset_attempted=True, reset_succeeded=True,
        ))

        with patch("src.layer4_execution.position_tracker.PositionTracker") as mock_pt_cls, \
             patch("src.layer4_execution.theta_gamma_cut.ThetaGammaCut") as mock_tg_cls, \
             patch("src.layer4_execution.doom_hedge.DoomHedge") as mock_dh_cls, \
             patch("src.layer4_execution.obi_sniper.OBISniperMode") as mock_obi_cls, \
             patch("src.layer4_execution.pegged_sor.PeggedSOR") as mock_sor_cls:

            mock_obi = MagicMock()
            mock_obi.update_orderbook.return_value = MagicMock(obi=0.5)
            mock_obi.get_execution_mode.return_value = ExecutionMode.SNIPER
            mock_obi_cls.return_value = mock_obi

            mock_sor = MagicMock()
            mock_sor_cls.return_value = mock_sor

            mock_pt = MagicMock()
            mock_pt.net_delta = 0.0
            mock_pt.get_positions_list.return_value = []
            mock_pt.get_snapshot.return_value = {}
            mock_pt_cls.return_value = mock_pt

            mock_tg = MagicMock()
            mock_tg_cls.return_value = mock_tg

            mock_dh = MagicMock()
            mock_dh_cls.return_value = mock_dh

            engine = ExecutionEngineV2(
                exchange=mock_exchange,
                redis_bus=MagicMock(),
                dry_run=True,
                mmp_guard=mock_mmp_guard,
            )
            engine._audit_logger = mock_audit
            engine._running = True

            mock_exchange.get_orderbook = AsyncMock(return_value=MagicMock(
                bids=[MagicMock(price=100.0, size=1.0)],
                asks=[MagicMock(price=101.0, size=1.0)],
            ))
            mock_exchange.submit_market_order = AsyncMock(return_value=OrderResult(
                symbol="BTC-USD-100000-P",
                side=OrderSide.BUY,
                status="filled",
                filled_quantity=1.0,
                avg_fill_price=100.0,
                timestamp=time.time(),
            ))

            await engine.execute_order("BTC-USD-100000-P", OrderSide.BUY, 1.0)

            audit_events = [c[0][0] for c in mock_audit.info.call_args_list]
            assert any("mmp_reset" in e for e in audit_events)

    @pytest.mark.asyncio
    async def test_audit_log_on_cancel_order(self):
        mock_exchange = MagicMock()
        mock_exchange.cancel_order = AsyncMock(return_value=OrderResult(
            symbol="BTC-USD-100000-P",
            side=OrderSide.BUY,
            status="cancelled",
            timestamp=time.time(),
        ))

        mock_audit = MagicMock()

        with patch("src.layer4_execution.position_tracker.PositionTracker") as mock_pt_cls, \
             patch("src.layer4_execution.theta_gamma_cut.ThetaGammaCut") as mock_tg_cls, \
             patch("src.layer4_execution.doom_hedge.DoomHedge") as mock_dh_cls, \
             patch("src.layer4_execution.obi_sniper.OBISniperMode") as mock_obi_cls, \
             patch("src.layer4_execution.pegged_sor.PeggedSOR") as mock_sor_cls:

            mock_obi_cls.return_value = MagicMock()
            mock_sor_cls.return_value = MagicMock()
            mock_pt_cls.return_value = MagicMock()
            mock_tg_cls.return_value = MagicMock()
            mock_dh_cls.return_value = MagicMock()

            engine = ExecutionEngineV2(
                exchange=mock_exchange,
                redis_bus=MagicMock(),
                dry_run=True,
            )
            engine._audit_logger = mock_audit

            await engine.cancel_order("ord123", "BTC-USD-100000-P")

            mock_exchange.cancel_order.assert_called_once_with("ord123", "BTC-USD-100000-P")
            audit_events = [c[0][0] for c in mock_audit.info.call_args_list]
            assert any("order_cancelled" in e for e in audit_events)

    @pytest.mark.asyncio
    async def test_audit_log_on_roll_operation(self):
        mock_exchange = MagicMock()
        mock_audit = MagicMock()

        with patch("src.layer4_execution.position_tracker.PositionTracker") as mock_pt_cls, \
             patch("src.layer4_execution.theta_gamma_cut.ThetaGammaCut") as mock_tg_cls, \
             patch("src.layer4_execution.doom_hedge.DoomHedge") as mock_dh_cls, \
             patch("src.layer4_execution.obi_sniper.OBISniperMode") as mock_obi_cls, \
             patch("src.layer4_execution.pegged_sor.PeggedSOR") as mock_sor_cls, \
             patch("src.layer4_execution.roll_executor.RollExecutor") as mock_roll_cls:

            mock_obi_cls.return_value = MagicMock()
            mock_sor_cls.return_value = MagicMock()
            mock_pt_cls.return_value = MagicMock()
            mock_tg_cls.return_value = MagicMock()
            mock_dh_cls.return_value = MagicMock()

            mock_roll = MagicMock()
            mock_roll.execute_roll = AsyncMock(return_value=MagicMock(success=True, retry_scheduled=False))
            mock_roll_cls.return_value = mock_roll

            engine = ExecutionEngineV2(
                exchange=mock_exchange,
                redis_bus=MagicMock(),
                dry_run=True,
            )
            engine._audit_logger = mock_audit

            action = {"action": "force_roll", "close_symbol": "A", "open_symbol": "B", "quantity": 1.0}
            await engine.execute_roll(action)

            mock_roll.execute_roll.assert_called_once_with(action)
            audit_events = [c[0][0] for c in mock_audit.info.call_args_list]
            assert any("roll_executed" in e for e in audit_events)

    def test_audit_log_entry_format(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "audit_test.db")
            cache = _OrderCache(db_path)

            cache.cache_order({"symbol": "A", "side": "buy", "quantity": 1.0})

            pending = cache.fetch_pending_orders()
            assert len(pending) == 1
            record = pending[0]
            assert "id" in record
            assert "order_data" in record
            assert "retry_count" in record
            assert record["order_data"]["symbol"] == "A"