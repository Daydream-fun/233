from __future__ import annotations

from dataclasses import dataclass

import structlog

from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI

logger = structlog.get_logger("avv2.mmp_status_guard")


@dataclass(frozen=True)
class MMPGuardResult:
    frozen: bool
    reset_attempted: bool
    reset_succeeded: bool


class MMPStatusGuard:

    def __init__(self, exchange_api: IOKXExchangeAPI) -> None:
        self._api = exchange_api

    async def is_frozen(self, underlying: str = "BTC-USD") -> bool:
        try:
            config = await self._api.get_mmp_config(underlying)
            frozen_interval = config.get("frozenInterval", 0)
            if isinstance(frozen_interval, str):
                return int(frozen_interval) > 0
            return int(frozen_interval) > 0
        except Exception as exc:
            logger.error("mmp_status_guard.get_config_failed", underlying=underlying, error=str(exc))
            return True

    async def ensure_unfrozen_or_reset(
        self, underlying: str = "BTC-USD"
    ) -> MMPGuardResult:
        frozen = await self.is_frozen(underlying)
        if not frozen:
            return MMPGuardResult(
                frozen=False, reset_attempted=False, reset_succeeded=False
            )

        try:
            await self._api.reset_mmp(underlying)
            logger.info(
                "mmp_status_guard.reset_succeeded",
                underlying=underlying,
            )
            return MMPGuardResult(
                frozen=True, reset_attempted=True, reset_succeeded=True
            )
        except Exception as exc:
            logger.error(
                "mmp_status_guard.reset_failed",
                underlying=underlying,
                error=str(exc),
            )
            return MMPGuardResult(
                frozen=True, reset_attempted=True, reset_succeeded=False
            )