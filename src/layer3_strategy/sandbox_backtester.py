import time
from dataclasses import dataclass
from typing import Optional

import structlog

from src.models.enums import StrategyType
from src.models.strategy_execution import SandboxReport
from src.layer3_strategy.option_assembler import CandidateStructure

logger = structlog.get_logger(__name__)

_MIN_PNL_RATIO = 1.5
_MAX_LOSS_PCT = 0.08
_MAX_NET_DELTA = 0.30
_MIN_OPEN_INTEREST = 100.0
_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class SandboxCheckResult:
    passed: bool
    pnl_ratio_ok: bool
    max_loss_ok: bool
    delta_ok: bool
    liquidity_ok: bool
    timeout_ok: bool
    reason: str


class SandboxBacktester:

    def __init__(
        self,
        min_pnl_ratio: float = _MIN_PNL_RATIO,
        max_loss_pct: float = _MAX_LOSS_PCT,
        max_net_delta: float = _MAX_NET_DELTA,
        min_open_interest: float = _MIN_OPEN_INTEREST,
        timeout_seconds: float = _TIMEOUT_SECONDS,
    ):
        self._min_pnl_ratio = min_pnl_ratio
        self._max_loss_pct = max_loss_pct
        self._max_net_delta = max_net_delta
        self._min_open_interest = min_open_interest
        self._timeout_seconds = timeout_seconds

    def validate(self, candidate: CandidateStructure, portfolio_value: float) -> SandboxCheckResult:
        start_time = time.monotonic()
        pnl_ratio_ok = candidate.theoretical_pnl_ratio >= self._min_pnl_ratio
        if portfolio_value <= 0:
            max_loss_ok = False
        else:
            max_loss_pct = candidate.max_loss / portfolio_value
            max_loss_ok = max_loss_pct <= self._max_loss_pct
        delta_ok = abs(candidate.net_delta) <= self._max_net_delta
        liquidity_ok = candidate.liquidity_score >= self._min_open_interest / max(self._min_open_interest + 1.0, 1.0)
        elapsed = time.monotonic() - start_time
        timeout_ok = elapsed <= self._timeout_seconds
        all_passed = pnl_ratio_ok and max_loss_ok and delta_ok and liquidity_ok and timeout_ok
        reasons = []
        if not pnl_ratio_ok:
            reasons.append(f"pnl_ratio={candidate.theoretical_pnl_ratio:.4f}<{self._min_pnl_ratio}")
        if not max_loss_ok:
            reasons.append(f"max_loss_pct>{self._max_loss_pct}")
        if not delta_ok:
            reasons.append(f"net_delta={candidate.net_delta:.4f}>+/-{self._max_net_delta}")
        if not liquidity_ok:
            reasons.append("liquidity_insufficient")
        if not timeout_ok:
            reasons.append(f"timeout={elapsed:.2f}s>{self._timeout_seconds}s")
        reason = "; ".join(reasons) if reasons else "all_checks_passed"
        result = SandboxCheckResult(
            passed=all_passed,
            pnl_ratio_ok=pnl_ratio_ok,
            max_loss_ok=max_loss_ok,
            delta_ok=delta_ok,
            liquidity_ok=liquidity_ok,
            timeout_ok=timeout_ok,
            reason=reason,
        )
        if all_passed:
            logger.info("sandbox_validation_passed", strategy_type=candidate.strategy_type.value, composite_score=candidate.composite_score)
        else:
            logger.warning("sandbox_validation_failed", reason=reason, strategy_type=candidate.strategy_type.value)
        return result

    def run_sandbox(
        self,
        candidate: CandidateStructure,
        portfolio_value: float,
        entry_timestamp: float = 0.0,
    ) -> Optional[SandboxReport]:
        check = self.validate(candidate, portfolio_value)
        if not check.passed:
            logger.warning("strategy_rejected_by_sandbox", reason=check.reason)
            return None
        report = SandboxReport(
            strategy_type=candidate.strategy_type,
            entry_timestamp=entry_timestamp,
            exit_timestamp=entry_timestamp + 86400.0,
            pnl=candidate.theoretical_pnl_ratio * candidate.max_loss,
            max_drawdown=-candidate.max_loss,
            sharpe_ratio=candidate.theoretical_pnl_ratio / max(abs(candidate.net_delta), 0.01),
            win_rate=min(candidate.theoretical_pnl_ratio / (candidate.theoretical_pnl_ratio + 1.0), 1.0),
            total_trades=1,
        )
        logger.info("sandbox_report_generated", strategy_type=report.strategy_type.value, pnl=report.pnl)
        return report
