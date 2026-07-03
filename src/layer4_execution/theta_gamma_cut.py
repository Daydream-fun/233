from __future__ import annotations

import time
from dataclasses import asdict
from typing import Any, Dict, List

import structlog

from src.models.enums import OrderSide
from src.models.position_order import PositionData

logger = structlog.get_logger(__name__)


class ThetaGammaCut:
    def __init__(
        self,
        check_interval_seconds: int = 30,
        profit_take_threshold: float = 0.50,
        force_roll_dte: int = 21,
        roll_retry_interval_minutes: int = 5,
        roll_max_retries: int = 12,
    ) -> None:
        self._check_interval_seconds = check_interval_seconds
        self._profit_take_threshold = profit_take_threshold
        self._force_roll_dte = force_roll_dte
        self._roll_retry_interval_minutes = roll_retry_interval_minutes
        self._roll_max_retries = roll_max_retries
        self._positions: List[PositionData] = []
        self._roll_retry_count: Dict[str, int] = {}
        self._last_roll_attempt: Dict[str, float] = {}

    def update_positions(self, positions: List[PositionData]) -> None:
        self._positions = list(positions)

    def check(self) -> List[Dict[str, Any]]:
        actions: List[Dict[str, Any]] = []
        now = time.time()

        for pos in self._positions:
            premium_paid = pos.entry_price
            if premium_paid > 0.0 and pos.unrealized_pnl > 0.0:
                pnl_ratio = pos.unrealized_pnl / premium_paid
                if pnl_ratio >= self._profit_take_threshold:
                    actions.append({
                        "action": "profit_take",
                        "symbol": pos.symbol,
                        "side": pos.side.value,
                        "unrealized_pnl": pos.unrealized_pnl,
                        "pnl_ratio": pnl_ratio,
                        "threshold": self._profit_take_threshold,
                    })
                    logger.info(
                        "theta_gamma_cut.profit_take",
                        symbol=pos.symbol,
                        pnl_ratio=round(pnl_ratio, 4),
                        threshold=self._profit_take_threshold,
                    )

            if 0.0 <= pos.dte <= self._force_roll_dte:
                symbol = pos.symbol
                retries = self._roll_retry_count.get(symbol, 0)
                if retries < self._roll_max_retries:
                    last_attempt = self._last_roll_attempt.get(symbol, 0.0)
                    if now - last_attempt >= self._roll_retry_interval_minutes * 60:
                        self._roll_retry_count[symbol] = retries + 1
                        self._last_roll_attempt[symbol] = now
                        actions.append({
                            "action": "force_roll",
                            "symbol": symbol,
                            "dte": pos.dte,
                            "force_roll_dte": self._force_roll_dte,
                            "attempt": retries + 1,
                            "max_retries": self._roll_max_retries,
                        })
                        logger.warning(
                            "theta_gamma_cut.force_roll",
                            symbol=symbol,
                            dte=pos.dte,
                            attempt=retries + 1,
                        )
                else:
                    logger.critical(
                        "theta_gamma_cut.roll_failed_max_retries",
                        symbol=symbol,
                        attempts=retries,
                    )

        return actions

    def get_status(self) -> Dict[str, Any]:
        return {
            "position_count": len(self._positions),
            "roll_retries": dict(self._roll_retry_count),
            "last_check": time.time(),
        }