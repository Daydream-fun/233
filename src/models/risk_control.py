import math
import warnings
from dataclasses import dataclass, field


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
class RiskControlParams:
    schema_version: str = "1.0"
    profit_take: float = 0.50
    force_roll_dte: int = 21
    doom_put_delta_max: float = 0.02
    doom_put_min_dte: int = 180
    max_position_size: float = 1.0
    max_portfolio_delta: float = 0.30
    max_portfolio_vega: float = 1000.0

    def __post_init__(self):
        object.__setattr__(self, 'profit_take', _clamp(self.profit_take, 0.0, 1.0, 'RiskControlParams.profit_take'))
        object.__setattr__(self, 'force_roll_dte', max(1, self.force_roll_dte))
        object.__setattr__(self, 'doom_put_delta_max', _clamp(self.doom_put_delta_max, 0.0, 1.0, 'RiskControlParams.doom_put_delta_max'))
        object.__setattr__(self, 'doom_put_min_dte', max(1, self.doom_put_min_dte))
        object.__setattr__(self, 'max_position_size', _clamp(self.max_position_size, 1e-10, math.inf, 'RiskControlParams.max_position_size'))
        object.__setattr__(self, 'max_portfolio_delta', _clamp(self.max_portfolio_delta, 1e-10, math.inf, 'RiskControlParams.max_portfolio_delta'))
        object.__setattr__(self, 'max_portfolio_vega', _clamp(self.max_portfolio_vega, 1e-10, math.inf, 'RiskControlParams.max_portfolio_vega'))


@dataclass(frozen=True)
class OBIMetrics:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    symbol: str = ""
    obi: float = 0.0
    bid_volume: float = 0.0
    ask_volume: float = 0.0
    spread_bps: float = 0.0
    depth_imbalance: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'OBIMetrics.timestamp'))
        object.__setattr__(self, 'obi', _clamp(self.obi, -1.0, 1.0, 'OBIMetrics.obi'))
        object.__setattr__(self, 'bid_volume', _clamp(self.bid_volume, 0.0, math.inf, 'OBIMetrics.bid_volume'))
        object.__setattr__(self, 'ask_volume', _clamp(self.ask_volume, 0.0, math.inf, 'OBIMetrics.ask_volume'))
        object.__setattr__(self, 'spread_bps', _clamp(self.spread_bps, 0.0, math.inf, 'OBIMetrics.spread_bps'))
        object.__setattr__(self, 'depth_imbalance', _clamp(self.depth_imbalance, -1.0, 1.0, 'OBIMetrics.depth_imbalance'))