from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.enums import OrderSide
from src.models.position_order import OrderResult


@pytest.fixture
def mock_settings():
    s = MagicMock()
    s.redis.host = "localhost"
    s.redis.port = 6379
    s.redis.db = 0
    s.redis.password = None
    s.exchange.sandbox_mode = True
    s.execution.theta_gamma_cut.check_interval_seconds = 1
    s.doom_hedge.allocation_rate_min = 0.05
    s.doom_hedge.allocation_rate_max = 0.10
    s.doom_hedge.put_delta_max = 0.02
    s.doom_hedge.put_min_dte = 180
    s.doom_hedge.failure_alert_days = 7
    return s


def test_l4_daemon_entry_calls_asyncio_run(mock_settings):
    with patch("src.main.asyncio.run") as mock_run, \
         patch("src.main._l4_daemon_main", new_callable=AsyncMock) as mock_main:
        from src.main import _l4_daemon_entry
        _l4_daemon_entry(mock_settings)
        mock_run.assert_called_once()


@pytest.mark.asyncio
async def test_l4_process_intent_executes_order_and_publishes():
    from src.main import _l4_process_intent

    engine = MagicMock()
    engine.execute_order = AsyncMock(return_value=OrderResult(
        symbol="BTC-USD-100000-P",
        side=OrderSide.BUY,
        status="filled",
        filled_quantity=1.0,
        avg_fill_price=100.0,
        timestamp=time.time(),
    ))

    redis_bus = MagicMock()

    intent_msg = {
        "symbol": "BTC-USD-100000-P",
        "side": "buy",
        "quantity": 1.0,
    }

    await _l4_process_intent(engine, redis_bus, intent_msg)

    engine.execute_order.assert_called_once_with(
        "BTC-USD-100000-P", OrderSide.BUY, 1.0,
    )
    redis_bus.publish.assert_called_once()
    call_args = redis_bus.publish.call_args
    assert call_args[0][0] == "execution:status"
    status_msg = call_args[0][1]
    assert status_msg["symbol"] == "BTC-USD-100000-P"
    assert status_msg["status"] == "filled"


@pytest.mark.asyncio
async def test_l4_process_intent_sell_side():
    from src.main import _l4_process_intent

    engine = MagicMock()
    engine.execute_order = AsyncMock(return_value=OrderResult(
        symbol="BTC-USD-100000-C",
        side=OrderSide.SELL,
        status="filled",
        filled_quantity=1.0,
        avg_fill_price=50.0,
        timestamp=time.time(),
    ))

    redis_bus = MagicMock()

    intent_msg = {
        "symbol": "BTC-USD-100000-C",
        "side": "sell",
        "quantity": 2.0,
    }

    await _l4_process_intent(engine, redis_bus, intent_msg)

    engine.execute_order.assert_called_once_with(
        "BTC-USD-100000-C", OrderSide.SELL, 2.0,
    )


@pytest.mark.asyncio
async def test_l4_process_regime_triggers_doom_hedge():
    from src.main import _l4_process_regime

    engine = MagicMock()
    engine._position_tracker.net_delta = -0.28
    engine._doom_hedge.should_activate.return_value = True

    doom_mgr = MagicMock()
    doom_mgr._attempt_doom_put_purchase = AsyncMock(return_value={"status": "purchased"})

    regime_msg = {"regime": "panic"}

    await _l4_process_regime(engine, doom_mgr, regime_msg)

    engine._doom_hedge.should_activate.assert_called_once_with(
        regime="panic", net_delta=-0.28,
    )
    doom_mgr._attempt_doom_put_purchase.assert_called_once_with(force_attempt=True)


@pytest.mark.asyncio
async def test_l4_process_regime_no_trigger_when_not_panic():
    from src.main import _l4_process_regime

    engine = MagicMock()
    engine._position_tracker.net_delta = -0.10
    engine._doom_hedge.should_activate.return_value = False

    doom_mgr = MagicMock()
    doom_mgr._attempt_doom_put_purchase = AsyncMock()

    regime_msg = {"regime": "chop"}

    await _l4_process_regime(engine, doom_mgr, regime_msg)

    doom_mgr._attempt_doom_put_purchase.assert_not_called()


@pytest.mark.asyncio
async def test_l4_run_theta_gamma_cycle_delegates_to_roll():
    from src.main import _l4_run_theta_gamma_cycle

    engine = MagicMock()
    engine.run_theta_gamma_check = AsyncMock(return_value=[
        {"action": "force_roll", "symbol": "BTC-USD-100000-P", "dte": 15},
    ])

    roll_executor = MagicMock()
    roll_executor.execute_roll = AsyncMock(return_value=MagicMock(success=True))

    redis_bus = MagicMock()

    await _l4_run_theta_gamma_cycle(engine, roll_executor, redis_bus)

    roll_executor.execute_roll.assert_called_once()


@pytest.mark.asyncio
async def test_l4_run_theta_gamma_cycle_profit_take_publishes():
    from src.main import _l4_run_theta_gamma_cycle

    engine = MagicMock()
    engine.run_theta_gamma_check = AsyncMock(return_value=[
        {"action": "profit_take", "symbol": "BTC-USD-100000-P", "unrealized_pnl": 500.0},
    ])

    roll_executor = MagicMock()
    roll_executor.execute_roll = AsyncMock()

    redis_bus = MagicMock()

    await _l4_run_theta_gamma_cycle(engine, roll_executor, redis_bus)

    redis_bus.publish.assert_called_once()
    call_args = redis_bus.publish.call_args
    assert call_args[0][0] == "execution:profit_take"
    roll_executor.execute_roll.assert_not_called()


@pytest.mark.asyncio
async def test_l4_daemon_main_creates_components(mock_settings):
    with patch("src.main.RedisStateBus") as mock_redis_cls, \
         patch("src.main.OKXAdapter") as mock_okx_cls, \
         patch("src.main.MarginPreChecker") as mock_margin_cls, \
         patch("src.main.MMPStatusGuard") as mock_mmp_cls, \
         patch("src.main.ExecutionEngineV2") as mock_engine_cls, \
         patch("src.main.RollExecutor") as mock_roll_cls, \
         patch("src.main.OrderStatusSynchronizer") as mock_sync_cls, \
         patch("src.main.DoomHedgeManager") as mock_doom_cls, \
         patch("src.main.ThetaGammaCut") as mock_tg_cls, \
         patch("src.main.EncryptedFileStore") as mock_secret_cls:

        mock_redis = MagicMock()
        mock_redis.is_connected = True
        mock_redis_cls.return_value = mock_redis

        mock_okx = MagicMock()
        mock_okx_cls.return_value = mock_okx

        mock_secret = MagicMock()
        mock_secret.get_exchange_credentials.return_value = {
            "api_key": "k", "secret": "s", "passphrase": "p",
        }
        mock_secret_cls.return_value = mock_secret

        mock_engine = MagicMock()
        mock_engine.start = AsyncMock()
        mock_engine.stop = AsyncMock()
        mock_engine._position_tracker = MagicMock()
        mock_engine._position_tracker.net_delta = 0.0
        mock_engine._position_tracker.get_positions_list.return_value = []
        mock_engine._doom_hedge = MagicMock()
        mock_engine._doom_hedge.should_activate.return_value = False
        mock_engine_cls.return_value = mock_engine

        mock_sync = MagicMock()
        mock_sync.start = AsyncMock()
        mock_sync.stop = AsyncMock()
        mock_sync_cls.return_value = mock_sync

        mock_doom = MagicMock()
        mock_doom._attempt_doom_put_purchase = AsyncMock(return_value={"status": "no_pending_cash"})
        mock_doom_cls.return_value = mock_doom

        mock_tg = MagicMock()
        mock_tg.update_positions = MagicMock()
        mock_tg.check.return_value = []
        mock_tg_cls.return_value = mock_tg

        from src.main import _l4_daemon_main

        task = asyncio.create_task(_l4_daemon_main(mock_settings))
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        mock_redis_cls.assert_called_once()
        mock_okx_cls.assert_called_once()
        mock_margin_cls.assert_called_once()
        mock_mmp_cls.assert_called_once()
        mock_engine_cls.assert_called_once()
        mock_engine.start.assert_called_once()
        mock_sync_cls.assert_called_once()
        mock_sync.start.assert_called_once()
        mock_doom_cls.assert_called_once()
        mock_tg_cls.assert_called_once()


@pytest.mark.asyncio
async def test_l4_daemon_main_subscribes_channels(mock_settings):
    with patch("src.main.RedisStateBus") as mock_redis_cls, \
         patch("src.main.OKXAdapter") as mock_okx_cls, \
         patch("src.main.MarginPreChecker") as mock_margin_cls, \
         patch("src.main.MMPStatusGuard") as mock_mmp_cls, \
         patch("src.main.ExecutionEngineV2") as mock_engine_cls, \
         patch("src.main.RollExecutor") as mock_roll_cls, \
         patch("src.main.OrderStatusSynchronizer") as mock_sync_cls, \
         patch("src.main.DoomHedgeManager") as mock_doom_cls, \
         patch("src.main.ThetaGammaCut") as mock_tg_cls, \
         patch("src.main.EncryptedFileStore") as mock_secret_cls:

        mock_redis = MagicMock()
        mock_redis.is_connected = True
        mock_redis_cls.return_value = mock_redis

        mock_okx = MagicMock()
        mock_okx_cls.return_value = mock_okx

        mock_secret = MagicMock()
        mock_secret.get_exchange_credentials.return_value = {
            "api_key": "k", "secret": "s", "passphrase": "p",
        }
        mock_secret_cls.return_value = mock_secret

        mock_engine = MagicMock()
        mock_engine.start = AsyncMock()
        mock_engine.stop = AsyncMock()
        mock_engine._position_tracker = MagicMock()
        mock_engine._position_tracker.net_delta = 0.0
        mock_engine._position_tracker.get_positions_list.return_value = []
        mock_engine._doom_hedge = MagicMock()
        mock_engine._doom_hedge.should_activate.return_value = False
        mock_engine_cls.return_value = mock_engine

        mock_sync = MagicMock()
        mock_sync.start = AsyncMock()
        mock_sync.stop = AsyncMock()
        mock_sync_cls.return_value = mock_sync

        mock_doom = MagicMock()
        mock_doom._attempt_doom_put_purchase = AsyncMock(return_value={"status": "no_pending_cash"})
        mock_doom_cls.return_value = mock_doom

        mock_tg = MagicMock()
        mock_tg.update_positions = MagicMock()
        mock_tg.check.return_value = []
        mock_tg_cls.return_value = mock_tg

        from src.main import _l4_daemon_main

        task = asyncio.create_task(_l4_daemon_main(mock_settings))
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        subscribe_calls = [c[0][0] for c in mock_redis.subscribe.call_args_list]
        assert "strategy:intent" in subscribe_calls
        assert "hmm:regime" in subscribe_calls