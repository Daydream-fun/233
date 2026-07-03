from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)


class MemoryLevel(str, Enum):
    NORMAL = "normal"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True)
class MemoryStatus:
    used_gb: float
    total_gb: float
    percent: float
    level: MemoryLevel
    should_degrade: bool


class MemoryMonitor:

    _WARNING_GB = 1.5
    _CRITICAL_GB = 2.0

    def __init__(self, redis_bus=None) -> None:
        self._redis_bus = redis_bus
        self._last_alert_level: Optional[MemoryLevel] = None

    def check(self) -> MemoryStatus:
        import psutil

        mem = psutil.virtual_memory()
        used_gb = mem.used / (1024 ** 3)
        total_gb = mem.total / (1024 ** 3)
        percent = mem.percent

        if used_gb >= self._CRITICAL_GB:
            level = MemoryLevel.CRITICAL
            should_degrade = True
        elif used_gb >= self._WARNING_GB:
            level = MemoryLevel.WARNING
            should_degrade = False
        else:
            level = MemoryLevel.NORMAL
            should_degrade = False

        status = MemoryStatus(
            used_gb=round(used_gb, 3),
            total_gb=round(total_gb, 3),
            percent=round(percent, 1),
            level=level,
            should_degrade=should_degrade,
        )

        if level != MemoryLevel.NORMAL and level != self._last_alert_level:
            self._publish_alert(level, status)
            self._last_alert_level = level
        elif level == MemoryLevel.NORMAL:
            self._last_alert_level = None

        return status

    def _publish_alert(self, level: MemoryLevel, status: MemoryStatus) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "level": level.value.upper(),
                "message": f"内存使用{status.used_gb:.2f}GB，{'需要降级' if status.should_degrade else '接近阈值'}",
                "source": "memory_monitor",
                "timestamp": time.time(),
                "used_gb": status.used_gb,
                "total_gb": status.total_gb,
            })
        except Exception as exc:
            logger.warning("memory_monitor.alert_publish_failed", error=str(exc))