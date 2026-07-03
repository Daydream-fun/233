from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import structlog

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

logger = structlog.get_logger("avv2.startup")


class AVVProcessManager:

    def __init__(self) -> None:
        self._orchestrator_proc: subprocess.Popen | None = None
        self._gateway_proc: subprocess.Popen | None = None
        self._running = False

    def _start_redis(self) -> bool:
        try:
            result = subprocess.run(
                ["redis-cli", "ping"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0 and "PONG" in result.stdout:
                logger.info("startup.redis_already_running")
                return True
        except Exception:
            pass

        try:
            proc = subprocess.Popen(
                ["redis-server"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(2)
            if proc.poll() is None:
                logger.info("startup.redis_started")
                return True
        except FileNotFoundError:
            logger.warning("startup.redis_not_found")

        logger.warning("startup.redis_unavailable_continuing_without")
        return False

    def _start_orchestrator(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PROJECT_ROOT)
        self._orchestrator_proc = subprocess.Popen(
            [sys.executable, "-m", "src.main"],
            cwd=str(PROJECT_ROOT),
            env=env,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
        logger.info("startup.orchestrator_started", pid=self._orchestrator_proc.pid)

    def _start_gateway(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PROJECT_ROOT)
        self._gateway_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.infrastructure.api_gateway:app",
             "--host", "0.0.0.0", "--port", "8000"],
            cwd=str(PROJECT_ROOT),
            env=env,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
        logger.info("startup.gateway_started", pid=self._gateway_proc.pid)

    def _stop_process(self, proc: subprocess.Popen, name: str) -> None:
        if proc is None or proc.poll() is not None:
            return
        logger.info("startup.stopping", process=name, pid=proc.pid)
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            logger.warning("startup.force_killing", process=name)
            proc.kill()
            proc.wait(timeout=5)
        logger.info("startup.stopped", process=name)

    def _shutdown(self) -> None:
        if not self._running:
            return
        self._running = False
        logger.info("startup.shutdown_initiated")
        self._stop_process(self._gateway_proc, "gateway")
        self._stop_process(self._orchestrator_proc, "orchestrator")
        logger.info("startup.shutdown_complete")

    def run(self) -> None:
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.dev.ConsoleRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(20),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )

        logger.info("startup.avv3_starting", root=str(PROJECT_ROOT))

        self._start_redis()
        self._start_orchestrator()
        time.sleep(2)
        self._start_gateway()

        self._running = True

        if sys.platform == "win32":
            try:
                while self._running:
                    line = input()
                    if line.strip().lower() in ("quit", "exit", "stop"):
                        break
            except (EOFError, KeyboardInterrupt):
                pass
        else:
            try:
                signal.signal(signal.SIGINT, lambda *_: self._shutdown())
                signal.signal(signal.SIGTERM, lambda *_: self._shutdown())
                while self._running:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass

        self._shutdown()


def main() -> None:
    mgr = AVVProcessManager()
    mgr.run()


if __name__ == "__main__":
    main()