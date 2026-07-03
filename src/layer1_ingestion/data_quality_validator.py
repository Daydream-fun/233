from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import List, Optional

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class ValidationResult:
    is_valid: bool = True
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class DataQualityValidator:

    _JUMP_THRESHOLD = 0.5

    def __init__(self, redis_bus=None, jump_threshold: float = 0.5) -> None:
        self._redis_bus = redis_bus
        self._jump_threshold = jump_threshold
        self._last_timestamp: Optional[float] = None
        self._last_price: Optional[float] = None

    def validate(self, data_point: dict) -> ValidationResult:
        errors: List[str] = []
        warnings: List[str] = []

        price = data_point.get("price")
        timestamp = data_point.get("timestamp")

        if price is None:
            errors.append("missing price")
        elif math.isnan(price) or math.isinf(price):
            errors.append(f"invalid price: {price}")
        elif price <= 0:
            errors.append(f"price must be positive: {price}")

        if timestamp is not None and self._last_timestamp is not None:
            if timestamp <= self._last_timestamp:
                errors.append(f"timestamp not increasing: {timestamp} <= {self._last_timestamp}")

        if price is not None and price > 0 and self._last_price is not None and self._last_price > 0:
            change_ratio = abs(price - self._last_price) / self._last_price
            if change_ratio > self._jump_threshold:
                warnings.append(f"abnormal price jump: {change_ratio:.2%}")

        is_valid = len(errors) == 0
        result = ValidationResult(is_valid=is_valid, errors=errors, warnings=warnings)

        if not is_valid:
            logger.warning("data_quality_validator.rejected", errors=errors, data=data_point)
            self._publish_alert(errors)

        if timestamp is not None:
            self._last_timestamp = timestamp
        if price is not None and price > 0:
            self._last_price = price

        return result

    def check_continuity(
        self,
        last_timestamp: float,
        current_timestamp: float,
        expected_interval: float,
        tolerance: float = 2.0,
    ) -> ValidationResult:
        errors: List[str] = []
        gap = current_timestamp - last_timestamp
        if gap > expected_interval * tolerance:
            errors.append(f"gap detected: {gap}s > expected {expected_interval}s * {tolerance}")

        is_valid = len(errors) == 0
        if not is_valid:
            logger.warning("data_quality_validator.continuity_gap", gap=gap, expected=expected_interval)
            self._publish_alert(errors)

        return ValidationResult(is_valid=is_valid, errors=errors, warnings=[])

    def _publish_alert(self, errors: List[str]) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "level": "WARNING",
                "message": f"数据质量校验失败: {'; '.join(errors)}",
                "source": "data_quality_validator",
                "timestamp": time.time(),
            })
        except Exception as exc:
            logger.warning("data_quality_validator.alert_publish_failed", error=str(exc))