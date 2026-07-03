from __future__ import annotations

import time
from collections import deque
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)


class FlashCrashDetector:

    def __init__(
        self,
        threshold_pct: float = 5.0,
        window_seconds: float = 60.0,
        protection_duration_seconds: float = 300.0,
        redis_bus=None,
    ) -> None:
        self._threshold_pct = threshold_pct
        self._window_seconds = window_seconds
        self._protection_duration = protection_duration_seconds
        self._redis_bus = redis_bus
        self._prices: deque = deque()
        self._crash_detected_at: Optional[float] = None
        self._alert_published = False

    def update_price(self, price: float, timestamp: float) -> None:
        self._prices.append((price, timestamp))
        self._cleanup_window(timestamp)
        if len(self._prices) >= 2:
            high_price = max(p for p, _ in self._prices)
            low_price = min(p for p, _ in self._prices)
            if high_price > 0 and (high_price - low_price) / high_price * 100 >= self._threshold_pct:
                if self._crash_detected_at is None:
                    self._crash_detected_at = timestamp
                    logger.warning(
                        "flash_crash.detected",
                        high=high_price,
                        low=low_price,
                        drop_pct=round((high_price - low_price) / high_price * 100, 2),
                    )
                    if not self._alert_published:
                        self._publish_alert()
                        self._alert_published = True

    def _cleanup_window(self, current_time: float) -> None:
        while self._prices and current_time - self._prices[0][1] > self._window_seconds:
            self._prices.popleft()

    @property
    def is_flash_crash_active(self) -> bool:
        if self._crash_detected_at is None:
            return False
        if time.time() - self._crash_detected_at > self._protection_duration:
            self._crash_detected_at = None
            self._alert_published = False
            return False
        return True

    def can_open_new_position(self) -> bool:
        return not self.is_flash_crash_active

    def can_close_position(self) -> bool:
        return True

    def can_doom_hedge(self) -> bool:
        return True

    def _publish_alert(self) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "level": "CRITICAL",
                "message": "闪崩保护已激活，暂停新开仓",
                "source": "flash_crash_detector",
                "timestamp": time.time(),
            })
        except Exception as exc:
            logger.warning("flash_crash.alert_publish_failed", error=str(exc))