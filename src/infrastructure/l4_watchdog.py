from __future__ import annotations

import asyncio
import time
from typing import Callable, Optional

import structlog

logger = structlog.get_logger(__name__)


class L4Watchdog:

    def __init__(
        self,
        redis_bus=None,
        max_restarts_per_hour: int = 3,
        heartbeat_timeout: float = 90.0,
        check_interval: float = 30.0,
    ) -> None:
        self._redis_bus = redis_bus
        self._max_restarts = max_restarts_per_hour
        self._heartbeat_timeout = heartbeat_timeout
        self._check_interval = check_interval
        self._restart_timestamps: list[float] = []
        self._stopped = False

    async def monitor_loop(self, l4_process, restart_fn: Callable[[], None]) -> None:
        while not self._stopped:
            try:
                if not l4_process.is_alive():
                    await self._handle_process_exit(l4_process, restart_fn)
                else:
                    await self._check_heartbeat(l4_process, restart_fn)
            except Exception as exc:
                logger.error("l4_watchdog.monitor_error", error=str(exc))
            await asyncio.sleep(self._check_interval)

    async def _handle_process_exit(self, l4_process, restart_fn: Callable[[], None]) -> None:
        now = time.time()
        recent = [t for t in self._restart_timestamps if now - t < 3600]

        if len(recent) < self._max_restarts:
            restart_fn()
            recent.append(now)
            self._restart_timestamps = recent
            self._publish_alert("WARNING", "L4进程退出，自动重启")
            logger.warning("l4_watchdog.process_exit_restarting", restarts=len(recent))
        else:
            self._publish_alert("CRITICAL", "L4进程1小时内重启超过3次，停止自动重启")
            logger.critical("l4_watchdog.max_restarts_exceeded", restarts=len(recent))
            self._stopped = True

    async def _check_heartbeat(self, l4_process, restart_fn: Callable[[], None]) -> None:
        if self._redis_bus is None:
            return

        try:
            heartbeat = self._redis_bus.get("l4:heartbeat")
            if heartbeat is None:
                return

            hb_time = 0.0
            if isinstance(heartbeat, dict):
                hb_time = float(heartbeat.get("timestamp", 0))
            elif isinstance(heartbeat, (int, float)):
                hb_time = float(heartbeat)

            if hb_time <= 0:
                return

            if time.time() - hb_time > self._heartbeat_timeout:
                logger.warning("l4_watchdog.heartbeat_timeout", elapsed=time.time() - hb_time)
                if l4_process.is_alive():
                    l4_process.terminate()
                    l4_process.join(timeout=10)

                now = time.time()
                recent = [t for t in self._restart_timestamps if now - t < 3600]
                if len(recent) < self._max_restarts:
                    restart_fn()
                    recent.append(now)
                    self._restart_timestamps = recent
                    self._publish_alert("WARNING", "L4心跳超时，终止并重启")
                else:
                    self._publish_alert("CRITICAL", "L4心跳超时且重启次数超限，停止自动重启")
                    self._stopped = True
        except Exception as exc:
            logger.warning("l4_watchdog.heartbeat_check_error", error=str(exc))

    def _publish_alert(self, level: str, message: str) -> None:
        if self._redis_bus is None:
            return
        try:
            self._redis_bus.publish("system:alert", {
                "level": level,
                "message": message,
                "source": "l4_watchdog",
                "timestamp": time.time(),
            })
        except Exception as exc:
            logger.warning("l4_watchdog.alert_publish_failed", error=str(exc))

    def stop(self) -> None:
        self._stopped = True