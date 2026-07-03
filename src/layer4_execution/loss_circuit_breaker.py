from __future__ import annotations

import time
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)


class LossCircuitBreaker:

    def __init__(
        self,
        consecutive_days: int = 3,
        reduction_ratio: float = 0.5,
        redis_bus=None,
    ) -> None:
        self._consecutive_days = consecutive_days
        self._reduction_ratio = reduction_ratio
        self._redis_bus = redis_bus
        self._daily_pnls: list[tuple[str, float]] = []
        self._consecutive_losses = 0
        self._active = False
        self._alert_published = False

    def update_daily_pnl(self, date: str, pnl: float) -> None:
        self._daily_pnls.append((date, pnl))
        if pnl < 0:
            self._consecutive_losses += 1
        else:
            self._consecutive_losses = 0
            self._active = False
            self._alert_published = False

        if self._consecutive_losses >= self._consecutive_days and not self._active:
            self._active = True
            logger.warning(
                "loss_circuit_breaker.activated",
                consecutive_losses=self._consecutive_losses,
                reduction_ratio=self._reduction_ratio,
            )
            if not self._alert_published:
                self._publish_alert()
                self._alert_published = True

    @property
    def is_circuit_break_active(self) -> bool:
        return self._active

    def get_position_reduction_ratio(self) -> float:
        if self._active:
            return self._reduction_ratio
        return 0.0

    def _publish_alert(self) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "level": "WARNING",
                "message": f"连续{self._consecutive_losses}天亏损，熔断激活，降仓至{int((1 - self._reduction_ratio) * 100)}%",
                "source": "loss_circuit_breaker",
                "timestamp": time.time(),
            })
        except Exception as exc:
            logger.warning("loss_circuit_breaker.alert_publish_failed", error=str(exc))