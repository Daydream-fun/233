from __future__ import annotations

import time

import structlog

logger = structlog.get_logger(__name__)


class L4HeartbeatPublisher:

    def __init__(self, redis_bus, interval: float = 30.0) -> None:
        self._redis_bus = redis_bus
        self._interval = interval
        self._last_publish = 0.0

    def publish(self) -> None:
        now = time.time()
        if now - self._last_publish >= self._interval:
            try:
                self._redis_bus.set("l4:heartbeat", {"timestamp": now})
                self._last_publish = now
            except Exception as exc:
                logger.warning("l4_heartbeat.publish_failed", error=str(exc))