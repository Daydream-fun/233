from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional

import structlog

from src.infrastructure.health_check import IHealthCheck
from src.infrastructure.redis_bus import _InMemoryFallback, IRedisStateBus
from src.infrastructure.secret_store import ISecretStore

logger = structlog.get_logger("avv2.startup_self_test")


@dataclass(frozen=True)
class CheckStepResult:
    step_name: str
    passed: bool
    error_message: str = ""
    duration_ms: float = 0.0


@dataclass(frozen=True)
class StartupCheckResult:
    steps: List[CheckStepResult] = field(default_factory=list)
    all_passed: bool = False
    degraded_mode: bool = False


class StartupSelfTest:

    def __init__(
        self,
        redis_bus: Optional[IRedisStateBus],
        secret_store: Optional[ISecretStore],
        okx_adapter=None,
        ws_connector=None,
        health_check: Optional[IHealthCheck] = None,
        dry_run: bool = False,
    ) -> None:
        self._redis_bus = redis_bus
        self._secret_store = secret_store
        self._okx_adapter = okx_adapter
        self._ws_connector = ws_connector
        self._health_check = health_check
        self._dry_run = dry_run
        self._degraded = False
        self._fallback_bus: Optional[_InMemoryFallback] = None

    def run_all_checks(self) -> StartupCheckResult:
        steps: List[CheckStepResult] = []
        degraded = False

        step = self._check_redis()
        steps.append(step)
        if not step.passed:
            degraded = True
            self._degraded = True
            self._fallback_bus = _InMemoryFallback()
            logger.warning("startup_self_test.redis_degraded", error=step.error_message)

        step = self._check_api_keys()
        steps.append(step)
        if not step.passed and not self._dry_run:
            return StartupCheckResult(
                steps=steps, all_passed=False, degraded_mode=degraded
            )

        step = self._check_okx_rest()
        steps.append(step)
        if not step.passed:
            degraded = True
            self._degraded = True

        step = self._check_okx_ws()
        steps.append(step)
        if not step.passed:
            degraded = True
            self._degraded = True

        step = self._check_layer_status()
        steps.append(step)
        if not step.passed:
            degraded = True
            self._degraded = True

        all_passed = all(s.passed for s in steps)
        result = StartupCheckResult(
            steps=steps, all_passed=all_passed, degraded_mode=degraded
        )
        self._publish_result_to_redis(result)
        return result

    def _check_redis(self) -> CheckStepResult:
        start = time.monotonic()
        try:
            if self._redis_bus is None:
                return CheckStepResult(
                    step_name="redis_connectivity",
                    passed=False,
                    error_message="redis_bus not provided",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            if hasattr(self._redis_bus, "is_connected") and not self._redis_bus.is_connected:
                return CheckStepResult(
                    step_name="redis_connectivity",
                    passed=False,
                    error_message="redis not connected",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            self._redis_bus.get("system:health")
            return CheckStepResult(
                step_name="redis_connectivity",
                passed=True,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:
            return CheckStepResult(
                step_name="redis_connectivity",
                passed=False,
                error_message=str(exc),
                duration_ms=(time.monotonic() - start) * 1000,
            )

    def _check_api_keys(self) -> CheckStepResult:
        start = time.monotonic()
        try:
            if self._secret_store is None:
                if self._dry_run:
                    return CheckStepResult(
                        step_name="api_key_validation",
                        passed=True,
                        error_message="dry_run mode, no secret_store",
                        duration_ms=(time.monotonic() - start) * 1000,
                    )
                return CheckStepResult(
                    step_name="api_key_validation",
                    passed=False,
                    error_message="secret_store not provided, cannot run live mode",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            creds = self._secret_store.get_exchange_credentials("okx")
            required_keys = ("api_key", "secret", "passphrase")
            missing = [k for k in required_keys if not creds.get(k)]
            if missing:
                if self._dry_run:
                    return CheckStepResult(
                        step_name="api_key_validation",
                        passed=True,
                        error_message=f"dry_run mode, missing keys: {missing}",
                        duration_ms=(time.monotonic() - start) * 1000,
                    )
                return CheckStepResult(
                    step_name="api_key_validation",
                    passed=False,
                    error_message=f"missing API keys: {missing}, refusing live mode",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            return CheckStepResult(
                step_name="api_key_validation",
                passed=True,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:
            return CheckStepResult(
                step_name="api_key_validation",
                passed=False,
                error_message=str(exc),
                duration_ms=(time.monotonic() - start) * 1000,
            )

    def _check_okx_rest(self) -> CheckStepResult:
        start = time.monotonic()
        try:
            if self._okx_adapter is None:
                return CheckStepResult(
                    step_name="okx_rest_connectivity",
                    passed=False,
                    error_message="okx_adapter not provided",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            import asyncio
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            if loop and loop.is_running():
                return CheckStepResult(
                    step_name="okx_rest_connectivity",
                    passed=True,
                    error_message="skipped_async_context",
                    duration_ms=(time.monotonic() - start) * 1000,
                )

            async def _do_check():
                try:
                    await self._okx_adapter.get_account_config()
                    return True
                except Exception:
                    return False

            result = asyncio.run(_do_check())
            if result:
                return CheckStepResult(
                    step_name="okx_rest_connectivity",
                    passed=True,
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            return CheckStepResult(
                step_name="okx_rest_connectivity",
                passed=False,
                error_message="get_account_config failed",
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:
            return CheckStepResult(
                step_name="okx_rest_connectivity",
                passed=False,
                error_message=str(exc),
                duration_ms=(time.monotonic() - start) * 1000,
            )

    def _check_okx_ws(self) -> CheckStepResult:
        start = time.monotonic()
        try:
            if self._ws_connector is None:
                return CheckStepResult(
                    step_name="okx_ws_connectivity",
                    passed=False,
                    error_message="ws_connector not provided",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            import asyncio
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            if loop and loop.is_running():
                return CheckStepResult(
                    step_name="okx_ws_connectivity",
                    passed=True,
                    error_message="skipped_async_context",
                    duration_ms=(time.monotonic() - start) * 1000,
                )

            async def _do_check():
                try:
                    await self._ws_connector.connect()
                    connected = self._ws_connector.is_connected()
                    if connected:
                        return True
                    return False
                except Exception:
                    return False

            result = asyncio.run(_do_check())
            if result:
                return CheckStepResult(
                    step_name="okx_ws_connectivity",
                    passed=True,
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            return CheckStepResult(
                step_name="okx_ws_connectivity",
                passed=False,
                error_message="ws connect/login failed",
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:
            return CheckStepResult(
                step_name="okx_ws_connectivity",
                passed=False,
                error_message=str(exc),
                duration_ms=(time.monotonic() - start) * 1000,
            )

    def _check_layer_status(self) -> CheckStepResult:
        start = time.monotonic()
        try:
            if self._health_check is None:
                return CheckStepResult(
                    step_name="layer_initialization",
                    passed=True,
                    error_message="health_check not provided, skipping",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            status = self._health_check.check()
            down_modules = []
            for field_name in (
                "data_ingestion",
                "hmm_engine",
                "strategy_engine",
                "execution_engine",
                "risk_monitor",
                "rl_engine",
            ):
                val = getattr(status, field_name, "healthy")
                if val in ("down", "critical"):
                    down_modules.append(f"{field_name}={val}")
            if down_modules:
                return CheckStepResult(
                    step_name="layer_initialization",
                    passed=False,
                    error_message=f"modules down: {down_modules}",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            return CheckStepResult(
                step_name="layer_initialization",
                passed=True,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as exc:
            return CheckStepResult(
                step_name="layer_initialization",
                passed=False,
                error_message=str(exc),
                duration_ms=(time.monotonic() - start) * 1000,
            )

    @property
    def degraded(self) -> bool:
        return self._degraded

    @property
    def fallback_bus(self) -> Optional[_InMemoryFallback]:
        return self._fallback_bus

    def _publish_result_to_redis(self, result: StartupCheckResult) -> None:
        if self._redis_bus is None:
            return
        try:
            import json
            data = {
                "all_passed": result.all_passed,
                "degraded_mode": result.degraded_mode,
                "steps": [
                    {
                        "step_name": s.step_name,
                        "passed": s.passed,
                        "error_message": s.error_message,
                        "duration_ms": s.duration_ms,
                    }
                    for s in result.steps
                ],
                "timestamp": time.time(),
            }
            self._redis_bus.set("startup:status", data, ttl_seconds=300)
        except Exception as exc:
            logger.warning("startup_self_test.redis_publish_failed", error=str(exc))