from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

import structlog

from src.infrastructure.redis_bus import IRedisStateBus
from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
from src.models.enums import OrderSide
from src.models.position_order import OrderResult

logger = structlog.get_logger("avv2.roll_executor")


@dataclass(frozen=True)
class RollResult:
    action: Dict[str, Any]
    close_result: Optional[OrderResult]
    open_result: Optional[OrderResult]
    success: bool
    retry_scheduled: bool


class RollExecutor:

    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        redis_bus: Optional[IRedisStateBus] = None,
    ) -> None:
        self._api = exchange_api
        self._redis_bus = redis_bus

    async def execute_roll(self, action: dict) -> RollResult:
        close_symbol = action.get("close_symbol", "")
        open_symbol = action.get("open_symbol", "")
        close_side_str = action.get("close_side", "sell")
        open_side_str = action.get("open_side", "buy")
        quantity = action.get("quantity", 1.0)

        close_side = OrderSide.SELL if close_side_str == "sell" else OrderSide.BUY
        open_side = OrderSide.BUY if open_side_str == "buy" else OrderSide.SELL

        close_result = await self._close_near_month(close_symbol, close_side, quantity)
        if close_result is None or close_result.status not in ("filled", "partial"):
            return RollResult(
                action=action,
                close_result=close_result,
                open_result=None,
                success=False,
                retry_scheduled=False,
            )

        open_result = await self._open_far_month(open_symbol, open_side, quantity)
        if open_result is None or open_result.status not in ("filled", "partial"):
            self._publish_partial_failure_alert(action, close_result, open_result)
            return RollResult(
                action=action,
                close_result=close_result,
                open_result=open_result,
                success=False,
                retry_scheduled=True,
            )

        return RollResult(
            action=action,
            close_result=close_result,
            open_result=open_result,
            success=True,
            retry_scheduled=False,
        )

    async def _close_near_month(
        self, symbol: str, side: OrderSide, quantity: float
    ) -> Optional[OrderResult]:
        try:
            return await self._api.submit_market_order(symbol, side, quantity)
        except Exception as exc:
            logger.error("roll_executor.close_failed", symbol=symbol, error=str(exc))
            return None

    async def _open_far_month(
        self, symbol: str, side: OrderSide, quantity: float
    ) -> Optional[OrderResult]:
        try:
            return await self._api.submit_market_order(symbol, side, quantity)
        except Exception as exc:
            logger.error("roll_executor.open_failed", symbol=symbol, error=str(exc))
            return None

    def _publish_partial_failure_alert(
        self,
        action: dict,
        close_result: Optional[OrderResult],
        open_result: Optional[OrderResult],
    ) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "alert_type": "roll_partial_failure",
                "action": action,
                "close_status": close_result.status if close_result else "none",
                "open_status": open_result.status if open_result else "none",
                "timestamp": time.time(),
            })
        except Exception as exc:
            logger.error("roll_executor.alert_publish_failed", error=str(exc))