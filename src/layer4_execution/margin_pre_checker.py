from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

import structlog

from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
from src.models.position_order import AccountBalance

logger = structlog.get_logger("avv2.margin_pre_checker")


@dataclass(frozen=True)
class MarginCheckResult:
    passed: bool
    current_margin_ratio: float
    max_margin_ratio: float
    estimated_post_ratio: float


class MarginPreChecker:

    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        max_margin_ratio: float = 0.15,
    ) -> None:
        self._api = exchange_api
        self._max_margin_ratio = max_margin_ratio
        self._cached_balance: Optional[AccountBalance] = None
        self._cache_timestamp: float = 0.0
        self._cache_ttl: float = 30.0

    async def check_before_order(
        self, estimated_margin_impact: float
    ) -> MarginCheckResult:
        balance = await self._get_balance()
        if balance is None:
            return MarginCheckResult(
                passed=False,
                current_margin_ratio=0.0,
                max_margin_ratio=self._max_margin_ratio,
                estimated_post_ratio=0.0,
            )

        current_ratio = balance.margin_ratio
        if balance.total_equity <= 0.0:
            estimated_post_ratio = float("inf") if estimated_margin_impact > 0 else 0.0
        else:
            estimated_post_ratio = (
                balance.used_margin + estimated_margin_impact
            ) / balance.total_equity

        passed = estimated_post_ratio <= self._max_margin_ratio

        return MarginCheckResult(
            passed=passed,
            current_margin_ratio=current_ratio,
            max_margin_ratio=self._max_margin_ratio,
            estimated_post_ratio=estimated_post_ratio,
        )

    async def _get_balance(self) -> Optional[AccountBalance]:
        now = time.time()
        if (
            self._cached_balance is not None
            and (now - self._cache_timestamp) < self._cache_ttl
        ):
            return self._cached_balance

        try:
            balance = await self._api.get_account_balance()
            self._cached_balance = balance
            self._cache_timestamp = time.time()
            return balance
        except Exception as exc:
            logger.error("margin_pre_checker.balance_fetch_failed", error=str(exc))
            return self._cached_balance