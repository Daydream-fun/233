import math
import warnings
from dataclasses import dataclass, field
from typing import Tuple

from src.models.enums import OrderSide, StrategyType, ExecutionMode


def _clamp(value: float, lo: float, hi: float, name: str) -> float:
    if math.isnan(value) or math.isinf(value):
        warnings.warn(f"{name}={value} invalid, truncated to {lo}")
        return lo
    if value < lo:
        warnings.warn(f"{name}={value} below {lo}, truncated to {lo}")
        return lo
    if value > hi:
        warnings.warn(f"{name}={value} above {hi}, truncated to {hi}")
        return hi
    return value


@dataclass(frozen=True)
class OptionLeg:
    symbol: str = ""
    option_type: str = "put"
    side: OrderSide = OrderSide.SELL
    strike: float = 0.0
    expiry: float = 0.0
    quantity: float = 0.0
    delta: float = 0.0
    premium: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'strike', _clamp(self.strike, 1e-10, math.inf, 'OptionLeg.strike'))
        object.__setattr__(self, 'expiry', _clamp(self.expiry, 1e-10, math.inf, 'OptionLeg.expiry'))
        object.__setattr__(self, 'quantity', _clamp(self.quantity, 1e-10, math.inf, 'OptionLeg.quantity'))
        object.__setattr__(self, 'delta', _clamp(self.delta, -1.0, 1.0, 'OptionLeg.delta'))
        object.__setattr__(self, 'premium', _clamp(self.premium, 0.0, math.inf, 'OptionLeg.premium'))
        if self.option_type not in ("call", "put"):
            old = self.option_type
            object.__setattr__(self, 'option_type', "put")
            warnings.warn(f"OptionLeg.option_type='{old}' invalid, defaulted to 'put'")


@dataclass(frozen=True)
class ExecutionParams:
    schema_version: str = "1.0"
    strategy_type: StrategyType = StrategyType.VERTICAL_SPREAD
    execution_mode: ExecutionMode = ExecutionMode.MAKER
    target_delta_range: Tuple[float, float] = (0.05, 0.20)
    max_slippage_bps: float = 5.0
    timeout_seconds: float = 30.0
    min_fill_ratio: float = 0.8

    def __post_init__(self):
        lo, hi = self.target_delta_range
        lo = _clamp(lo, 1e-10, 0.30, 'ExecutionParams.target_delta_range[0]')
        hi = _clamp(hi, 1e-10, 0.30, 'ExecutionParams.target_delta_range[1]')
        if lo <= 0.0:
            lo = 1e-10
            warnings.warn("ExecutionParams.target_delta_range[0] must be > 0.0, truncated to 1e-10")
        if hi > 0.30:
            hi = 0.30
            warnings.warn("ExecutionParams.target_delta_range[1] must be <= 0.30, truncated to 0.30")
        if lo > hi:
            warnings.warn(f"ExecutionParams.target_delta_range lo={lo} > hi={hi}, swapped")
            lo, hi = hi, lo
        object.__setattr__(self, 'target_delta_range', (lo, hi))
        object.__setattr__(self, 'max_slippage_bps', _clamp(self.max_slippage_bps, 0.0, math.inf, 'ExecutionParams.max_slippage_bps'))
        object.__setattr__(self, 'timeout_seconds', _clamp(self.timeout_seconds, 1e-10, math.inf, 'ExecutionParams.timeout_seconds'))
        object.__setattr__(self, 'min_fill_ratio', _clamp(self.min_fill_ratio, 1e-10, 1.0, 'ExecutionParams.min_fill_ratio'))


@dataclass(frozen=True)
class SandboxReport:
    schema_version: str = "1.0"
    strategy_type: StrategyType = StrategyType.VERTICAL_SPREAD
    entry_timestamp: float = 0.0
    exit_timestamp: float = 0.0
    pnl: float = 0.0
    max_drawdown: float = 0.0
    sharpe_ratio: float = 0.0
    win_rate: float = 0.0
    total_trades: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'entry_timestamp', _clamp(self.entry_timestamp, 0.0, math.inf, 'SandboxReport.entry_timestamp'))
        object.__setattr__(self, 'exit_timestamp', _clamp(self.exit_timestamp, 0.0, math.inf, 'SandboxReport.exit_timestamp'))
        object.__setattr__(self, 'max_drawdown', _clamp(self.max_drawdown, -math.inf, 0.0, 'SandboxReport.max_drawdown'))
        object.__setattr__(self, 'win_rate', _clamp(self.win_rate, 0.0, 1.0, 'SandboxReport.win_rate'))
        if self.total_trades < 0:
            object.__setattr__(self, 'total_trades', 0)
            warnings.warn("SandboxReport.total_trades < 0, truncated to 0")
        if self.exit_timestamp < self.entry_timestamp:
            object.__setattr__(self, 'exit_timestamp', self.entry_timestamp)
            warnings.warn("SandboxReport.exit_timestamp < entry_timestamp, corrected")