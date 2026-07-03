from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer4_execution.l4_heartbeat_publisher import L4HeartbeatPublisher
from src.infrastructure.l4_watchdog import L4Watchdog


class TestL4HeartbeatPublisher:

    def test_publish_sets_redis_key(self):
        redis_bus = MagicMock()
        publisher = L4HeartbeatPublisher(redis_bus=redis_bus, interval=30.0)
        publisher.publish()

        redis_bus.set.assert_called_once()
        call_args = redis_bus.set.call_args
        assert call_args[0][0] == "l4:heartbeat"
        payload = call_args[0][1]
        assert "timestamp" in payload
        assert payload["timestamp"] > 0

    def test_publish_respects_interval(self):
        redis_bus = MagicMock()
        publisher = L4HeartbeatPublisher(redis_bus=redis_bus, interval=30.0)
        publisher.publish()
        publisher.publish()
        assert redis_bus.set.call_count == 1

    def test_publish_after_interval_elapsed(self):
        redis_bus = MagicMock()
        publisher = L4HeartbeatPublisher(redis_bus=redis_bus, interval=30.0)
        publisher.publish()
        publisher._last_publish = time.time() - 31.0
        publisher.publish()
        assert redis_bus.set.call_count == 2


class TestL4Watchdog:

    @pytest.mark.asyncio
    async def test_watchdog_restarts_on_process_exit(self):
        redis_bus = MagicMock()
        watchdog = L4Watchdog(redis_bus=redis_bus, check_interval=0.1)

        mock_process = MagicMock()
        mock_process.is_alive.return_value = False

        restart_fn = MagicMock()

        async def run_one_check():
            if not mock_process.is_alive():
                await watchdog._handle_process_exit(mock_process, restart_fn)
            else:
                await watchdog._check_heartbeat(mock_process, restart_fn)

        await run_one_check()

        restart_fn.assert_called_once()
        alert_calls = redis_bus.publish.call_args_list
        assert any(c[0][0] == "system:alert" and c[0][1]["level"] == "WARNING" for c in alert_calls)

    @pytest.mark.asyncio
    async def test_watchdog_stops_after_max_restarts(self):
        redis_bus = MagicMock()
        watchdog = L4Watchdog(redis_bus=redis_bus, max_restarts_per_hour=3, check_interval=0.1)

        mock_process = MagicMock()
        mock_process.is_alive.return_value = False

        restart_fn = MagicMock()

        for _ in range(4):
            await watchdog._handle_process_exit(mock_process, restart_fn)

        assert watchdog._stopped is True
        alert_calls = redis_bus.publish.call_args_list
        critical_calls = [c for c in alert_calls if c[0][0] == "system:alert" and c[0][1]["level"] == "CRITICAL"]
        assert len(critical_calls) >= 1

    @pytest.mark.asyncio
    async def test_watchdog_heartbeat_timeout_restarts(self):
        redis_bus = MagicMock()
        redis_bus.get.return_value = {"timestamp": time.time() - 100.0}

        watchdog = L4Watchdog(
            redis_bus=redis_bus,
            heartbeat_timeout=90.0,
            check_interval=0.1,
        )

        mock_process = MagicMock()
        mock_process.is_alive.return_value = True

        restart_fn = MagicMock()

        await watchdog._check_heartbeat(mock_process, restart_fn)

        mock_process.terminate.assert_called_once()
        restart_fn.assert_called_once()

    @pytest.mark.asyncio
    async def test_watchdog_healthy_no_action(self):
        redis_bus = MagicMock()
        redis_bus.get.return_value = {"timestamp": time.time()}

        watchdog = L4Watchdog(
            redis_bus=redis_bus,
            heartbeat_timeout=90.0,
            check_interval=0.1,
        )

        mock_process = MagicMock()
        mock_process.is_alive.return_value = True

        restart_fn = MagicMock()

        await watchdog._check_heartbeat(mock_process, restart_fn)

        mock_process.terminate.assert_not_called()
        restart_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_watchdog_no_redis_skips_heartbeat_check(self):
        watchdog = L4Watchdog(redis_bus=None, check_interval=0.1)

        mock_process = MagicMock()
        mock_process.is_alive.return_value = True

        restart_fn = MagicMock()

        await watchdog._check_heartbeat(mock_process, restart_fn)

        restart_fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_watchdog_monitor_loop_exits_on_stopped(self):
        redis_bus = MagicMock()
        watchdog = L4Watchdog(redis_bus=redis_bus, check_interval=0.05)

        mock_process = MagicMock()
        mock_process.is_alive.return_value = False

        restart_fn = MagicMock()

        watchdog._max_restarts = 0
        watchdog._stopped = False

        task = asyncio.create_task(
            watchdog.monitor_loop(mock_process, restart_fn)
        )
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    def test_watchdog_stop(self):
        watchdog = L4Watchdog()
        assert watchdog._stopped is False
        watchdog.stop()
        assert watchdog._stopped is True