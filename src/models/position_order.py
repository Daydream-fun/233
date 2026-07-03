import math
import warnings
from dataclasses import dataclass

from src.models.enums import OrderSide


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


_VALID_ACCOUNT_TYPES = frozenset({"main", "hedge"})


@dataclass(frozen=True)
class PositionData:
    schema_version: str = "1.0"
    symbol: str = ""
    account_type: str = "main"
    side: OrderSide = OrderSide.BUY
    quantity: float = 0.0
    entry_price: float = 0.0
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    dte: float = 0.0

    def __post_init__(self):
        if self.account_type not in _VALID_ACCOUNT_TYPES:
            old = self.account_type
            object.__setattr__(self, 'account_type', "main")
            warnings.warn(f"PositionData.account_type='{old}' invalid, defaulted to 'main'")
        object.__setattr__(self, 'quantity', _clamp(self.quantity, 0.0, math.inf, 'PositionData.quantity'))
        object.__setattr__(self, 'entry_price', _clamp(self.entry_price, 1e-10, math.inf, 'PositionData.entry_price'))
        object.__setattr__(self, 'current_price', _clamp(self.current_price, 1e-10, math.inf, 'PositionData.current_price'))
        object.__setattr__(self, 'delta', _clamp(self.delta, -1.0, 1.0, 'PositionData.delta'))
        object.__setattr__(self, 'gamma', _clamp(self.gamma, 0.0, math.inf, 'PositionData.gamma'))
        object.__setattr__(self, 'vega', _clamp(self.vega, 0.0, math.inf, 'PositionData.vega'))
        object.__setattr__(self, 'dte', _clamp(self.dte, 0.0, math.inf, 'PositionData.dte'))


@dataclass(frozen=True)
class OrderResult:
    schema_version: str = "1.0"
    order_id: str = ""
    symbol: str = ""
    side: OrderSide = OrderSide.BUY
    order_type: str = "limit"
    quantity: float = 0.0
    filled_quantity: float = 0.0
    price: float = 0.0
    avg_fill_price: float = 0.0
    status: str = "pending"
    timestamp: float = 0.0
    slippage_bps: float = 0.0
    fee: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'quantity', _clamp(self.quantity, 1e-10, math.inf, 'OrderResult.quantity'))
        object.__setattr__(self, 'filled_quantity', _clamp(self.filled_quantity, 0.0, self.quantity, 'OrderResult.filled_quantity'))
        object.__setattr__(self, 'price', _clamp(self.price, 1e-10, math.inf, 'OrderResult.price'))
        object.__setattr__(self, 'avg_fill_price', _clamp(self.avg_fill_price, 0.0, math.inf, 'OrderResult.avg_fill_price'))
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'OrderResult.timestamp'))
        object.__setattr__(self, 'slippage_bps', _clamp(self.slippage_bps, 0.0, math.inf, 'OrderResult.slippage_bps'))
        object.__setattr__(self, 'fee', _clamp(self.fee, 0.0, math.inf, 'OrderResult.fee'))
        if self.status not in ("pending", "partial", "filled", "cancelled", "rejected"):
            old = self.status
            object.__setattr__(self, 'status', "rejected")
            warnings.warn(f"OrderResult.status='{old}' invalid, defaulted to 'rejected'")


@dataclass(frozen=True)
class AccountBalance:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    total_equity: float = 0.0
    available_margin: float = 0.0
    used_margin: float = 0.0
    unrealized_pnl: float = 0.0
    margin_ratio: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'AccountBalance.timestamp'))
        object.__setattr__(self, 'used_margin', _clamp(self.used_margin, 0.0, math.inf, 'AccountBalance.used_margin'))
        object.__setattr__(self, 'margin_ratio', _clamp(self.margin_ratio, 0.0, math.inf, 'AccountBalance.margin_ratio'))