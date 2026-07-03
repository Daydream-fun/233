from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional

import structlog

from src.infrastructure.redis_bus import IRedisStateBus
from src.layer4_execution.position_tracker import PositionTracker
from src.models.position_order import PositionData

logger = structlog.get_logger("avv2.order_status_synchronizer")


class OrderStatusSynchronizer:

    def __init__(
        self,
        ws_connector=None,
        position_tracker: Optional[PositionTracker] = None,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None:
        self._ws_connector = ws_connector
        self._position_tracker = position_tracker
        self._redis_bus = redis_bus
        self._running = False

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        if self._ws_connector is not None:
            self._ws_connector.register_callback("orders", self._on_order_update)
            await self._ws_connector.subscribe_orders()
        logger.info("order_status_synchronizer.started")

    async def stop(self) -> None:
        self._running = False
        logger.info("order_status_synchronizer.stopped")

    def _on_order_update(self, data: dict) -> None:
        if not self._running:
            return

        arg = data.get("arg", {})
        channel = arg.get("channel", "")
        if channel != "orders":
            return

        order_data_list = data.get("data", [])
        for order_data in order_data_list:
            state = order_data.get("state", "")
            self._process_order_state(state, order_data)

    def _process_order_state(self, state: str, order_data: dict) -> None:
        if state == "filled":
            self._handle_filled(order_data)
        elif state == "canceled":
            self._handle_canceled(order_data)
        elif state == "rejected":
            self._handle_rejected(order_data)

    def _handle_filled(self, order_data: dict) -> None:
        if self._position_tracker is not None:
            from src.models.enums import OrderSide
            side = OrderSide.BUY if order_data.get("side") == "buy" else OrderSide.SELL
            pos = PositionData(
                symbol=order_data.get("instId", ""),
                side=side,
                quantity=float(order_data.get("fillPx", order_data.get("sz", 0))),
                entry_price=float(order_data.get("avgPx", order_data.get("fillPx", 0))),
                current_price=float(order_data.get("avgPx", order_data.get("fillPx", 0))),
                delta=0.0,
                gamma=0.0,
                vega=0.0,
                dte=0.0,
            )
            self._position_tracker.on_fill(pos)

        if self._redis_bus is not None:
            try:
                self._redis_bus.publish("execution:fill_sync", {
                    "order_id": order_data.get("ordId", ""),
                    "symbol": order_data.get("instId", ""),
                    "side": order_data.get("side", ""),
                    "filled_quantity": order_data.get("sz", ""),
                    "avg_price": order_data.get("avgPx", ""),
                    "timestamp": time.time(),
                })
            except Exception as exc:
                logger.error("order_status_synchronizer.fill_publish_failed", error=str(exc))

        logger.info(
            "order_status_synchronizer.order_filled",
            order_id=order_data.get("ordId", ""),
            symbol=order_data.get("instId", ""),
        )

    def _handle_canceled(self, order_data: dict) -> None:
        if self._redis_bus is not None:
            try:
                self._redis_bus.publish("execution:cancel", {
                    "order_id": order_data.get("ordId", ""),
                    "symbol": order_data.get("instId", ""),
                    "timestamp": time.time(),
                })
            except Exception as exc:
                logger.error("order_status_synchronizer.cancel_publish_failed", error=str(exc))

        logger.info(
            "order_status_synchronizer.order_canceled",
            order_id=order_data.get("ordId", ""),
            symbol=order_data.get("instId", ""),
        )

    def _handle_rejected(self, order_data: dict) -> None:
        if self._redis_bus is not None:
            try:
                self._redis_bus.publish("system:alert", {
                    "alert_type": "order_rejected",
                    "order_id": order_data.get("ordId", ""),
                    "symbol": order_data.get("instId", ""),
                    "error_code": order_data.get("sCode", ""),
                    "error_message": order_data.get("sMsg", ""),
                    "timestamp": time.time(),
                })
            except Exception as exc:
                logger.error("order_status_synchronizer.alert_publish_failed", error=str(exc))

        logger.warning(
            "order_status_synchronizer.order_rejected",
            order_id=order_data.get("ordId", ""),
            symbol=order_data.get("instId", ""),
        )

    @property
    def is_running(self) -> bool:
        return self._running