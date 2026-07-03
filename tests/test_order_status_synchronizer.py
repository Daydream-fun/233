from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.layer4_execution.order_status_synchronizer import OrderStatusSynchronizer
from src.layer4_execution.position_tracker import PositionTracker
from src.models.enums import OrderSide
from src.models.position_order import PositionData


class TestOrderStatusSynchronizerStartStop:
    @pytest.mark.asyncio
    async def test_start_registers_callback(self):
        ws = MagicMock()
        ws.register_callback = MagicMock()
        ws.subscribe_orders = AsyncMock()
        sync = OrderStatusSynchronizer(ws_connector=ws)
        await sync.start()
        ws.register_callback.assert_called_once_with("orders", sync._on_order_update)
        ws.subscribe_orders.assert_called_once()
        assert sync.is_running is True

    @pytest.mark.asyncio
    async def test_start_idempotent(self):
        ws = MagicMock()
        ws.register_callback = MagicMock()
        ws.subscribe_orders = AsyncMock()
        sync = OrderStatusSynchronizer(ws_connector=ws)
        await sync.start()
        await sync.start()
        assert ws.subscribe_orders.call_count == 1

    @pytest.mark.asyncio
    async def test_stop(self):
        ws = MagicMock()
        ws.register_callback = MagicMock()
        ws.subscribe_orders = AsyncMock()
        sync = OrderStatusSynchronizer(ws_connector=ws)
        await sync.start()
        await sync.stop()
        assert sync.is_running is False

    @pytest.mark.asyncio
    async def test_start_without_ws_connector(self):
        sync = OrderStatusSynchronizer(ws_connector=None)
        await sync.start()
        assert sync.is_running is True


class TestOrderStatusSynchronizerFilled:
    def test_filled_updates_position_tracker(self):
        tracker = PositionTracker()
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=tracker,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "filled",
                "ordId": "ord123",
                "instId": "BTC-USD-100000-P",
                "side": "buy",
                "sz": "1.0",
                "avgPx": "500.0",
                "fillPx": "500.0",
            }],
        }
        sync._on_order_update(data)

        assert len(tracker.get_positions_list()) == 1

    def test_filled_publishes_to_redis(self):
        tracker = PositionTracker()
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=tracker,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "filled",
                "ordId": "ord123",
                "instId": "BTC-USD-100000-P",
                "side": "buy",
                "sz": "1.0",
                "avgPx": "500.0",
            }],
        }
        sync._on_order_update(data)

        redis_bus.publish.assert_called_once()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "execution:fill_sync"
        assert call_args[0][1]["order_id"] == "ord123"

    def test_filled_without_tracker(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "filled",
                "ordId": "ord123",
                "instId": "BTC-USD-100000-P",
                "side": "buy",
                "sz": "1.0",
                "avgPx": "500.0",
            }],
        }
        sync._on_order_update(data)
        redis_bus.publish.assert_called_once()


class TestOrderStatusSynchronizerCanceled:
    def test_canceled_publishes_to_redis(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "canceled",
                "ordId": "ord456",
                "instId": "BTC-USD-100000-C",
            }],
        }
        sync._on_order_update(data)

        redis_bus.publish.assert_called_once()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "execution:cancel"
        assert call_args[0][1]["order_id"] == "ord456"


class TestOrderStatusSynchronizerRejected:
    def test_rejected_publishes_alert(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "rejected",
                "ordId": "ord789",
                "instId": "BTC-USD-95000-P",
                "sCode": "51001",
                "sMsg": "Insufficient margin",
            }],
        }
        sync._on_order_update(data)

        redis_bus.publish.assert_called_once()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "system:alert"
        assert call_args[0][1]["alert_type"] == "order_rejected"
        assert call_args[0][1]["order_id"] == "ord789"


class TestOrderStatusSynchronizerIgnoreNonOrders:
    def test_ignores_non_orders_channel(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "account"},
            "data": [{"totalEq": "100000"}],
        }
        sync._on_order_update(data)
        redis_bus.publish.assert_not_called()

    def test_ignores_when_not_running(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )

        data = {
            "arg": {"channel": "orders"},
            "data": [{
                "state": "filled",
                "ordId": "ord123",
                "instId": "BTC-USD-100000-P",
                "side": "buy",
                "sz": "1.0",
                "avgPx": "500.0",
            }],
        }
        sync._on_order_update(data)
        redis_bus.publish.assert_not_called()

    def test_handles_multiple_orders_in_data(self):
        redis_bus = MagicMock()
        sync = OrderStatusSynchronizer(
            ws_connector=None,
            position_tracker=None,
            redis_bus=redis_bus,
        )
        sync._running = True

        data = {
            "arg": {"channel": "orders"},
            "data": [
                {
                    "state": "filled",
                    "ordId": "ord1",
                    "instId": "BTC-USD-100000-P",
                    "side": "buy",
                    "sz": "1.0",
                    "avgPx": "500.0",
                },
                {
                    "state": "canceled",
                    "ordId": "ord2",
                    "instId": "BTC-USD-95000-C",
                },
            ],
        }
        sync._on_order_update(data)
        assert redis_bus.publish.call_count == 2