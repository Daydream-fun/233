import math
import warnings
from dataclasses import dataclass, field
from typing import Tuple

from src.models.enums import DataQuality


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
class OrderBookLevel:
    price: float
    size: float

    def __post_init__(self):
        object.__setattr__(self, 'price', _clamp(self.price, 1e-10, math.inf, 'OrderBookLevel.price'))
        object.__setattr__(self, 'size', _clamp(self.size, 0.0, math.inf, 'OrderBookLevel.size'))


@dataclass(frozen=True)
class MarketDataPoint:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    symbol: str = ""
    price: float = 0.0
    volume: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    funding_rate: float = 0.0
    data_quality: DataQuality = DataQuality.NORMAL

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'MarketDataPoint.timestamp'))
        object.__setattr__(self, 'price', _clamp(self.price, 1e-10, math.inf, 'MarketDataPoint.price'))
        object.__setattr__(self, 'volume', _clamp(self.volume, 0.0, math.inf, 'MarketDataPoint.volume'))
        object.__setattr__(self, 'bid', _clamp(self.bid, 1e-10, math.inf, 'MarketDataPoint.bid'))
        object.__setattr__(self, 'ask', _clamp(self.ask, 1e-10, math.inf, 'MarketDataPoint.ask'))
        object.__setattr__(self, 'funding_rate', _clamp(self.funding_rate, -1.0, 1.0, 'MarketDataPoint.funding_rate'))


@dataclass(frozen=True)
class OrderBookData:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    symbol: str = ""
    bids: Tuple[OrderBookLevel, ...] = field(default_factory=tuple)
    asks: Tuple[OrderBookLevel, ...] = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'OrderBookData.timestamp'))


@dataclass(frozen=True)
class OptionQuote:
    schema_version: str = "1.0"
    symbol: str = ""
    strike: float = 0.0
    expiry: float = 0.0
    option_type: str = "put"
    bid: float = 0.0
    ask: float = 0.0
    implied_vol: float = 0.0
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    open_interest: float = 0.0
    volume: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'strike', _clamp(self.strike, 1e-10, math.inf, 'OptionQuote.strike'))
        object.__setattr__(self, 'expiry', _clamp(self.expiry, 1e-10, math.inf, 'OptionQuote.expiry'))
        object.__setattr__(self, 'bid', _clamp(self.bid, 0.0, math.inf, 'OptionQuote.bid'))
        object.__setattr__(self, 'ask', _clamp(self.ask, 0.0, math.inf, 'OptionQuote.ask'))
        object.__setattr__(self, 'implied_vol', _clamp(self.implied_vol, 1e-10, math.inf, 'OptionQuote.implied_vol'))
        object.__setattr__(self, 'delta', _clamp(self.delta, -1.0, 1.0, 'OptionQuote.delta'))
        object.__setattr__(self, 'gamma', _clamp(self.gamma, 0.0, math.inf, 'OptionQuote.gamma'))
        object.__setattr__(self, 'vega', _clamp(self.vega, 0.0, math.inf, 'OptionQuote.vega'))
        object.__setattr__(self, 'open_interest', _clamp(self.open_interest, 0.0, math.inf, 'OptionQuote.open_interest'))
        object.__setattr__(self, 'volume', _clamp(self.volume, 0.0, math.inf, 'OptionQuote.volume'))
        if self.option_type not in ("call", "put"):
            old = self.option_type
            object.__setattr__(self, 'option_type', "put")
            warnings.warn(f"OptionQuote.option_type='{old}' invalid, defaulted to 'put'")


@dataclass(frozen=True)
class OrderBookDelta:
    schema_version: str = "1.0"
    symbol: str = ""
    exchange_timestamp: float = 0.0
    local_timestamp: float = 0.0
    bids_delta: Tuple[OrderBookLevel, ...] = field(default_factory=tuple)
    asks_delta: Tuple[OrderBookLevel, ...] = field(default_factory=tuple)
    is_snapshot: bool = False
    sequence: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'exchange_timestamp', _clamp(self.exchange_timestamp, 0.0, math.inf, 'OrderBookDelta.exchange_timestamp'))
        object.__setattr__(self, 'local_timestamp', _clamp(self.local_timestamp, 0.0, math.inf, 'OrderBookDelta.local_timestamp'))
        if self.sequence < 0:
            object.__setattr__(self, 'sequence', 0)


@dataclass(frozen=True)
class OptionChainData:
    schema_version: str = "1.0"
    underlying: str = ""
    spot_price: float = 0.0
    timestamp: float = 0.0
    quotes: Tuple[OptionQuote, ...] = field(default_factory=tuple)

    def __post_init__(self):
        object.__setattr__(self, 'spot_price', _clamp(self.spot_price, 1e-10, math.inf, 'OptionChainData.spot_price'))
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'OptionChainData.timestamp'))