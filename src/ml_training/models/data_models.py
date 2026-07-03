from enum import Enum
from dataclasses import dataclass
from typing import Optional


class DataQuality(str, Enum):
    NORMAL = "normal"
    DEGRADED = "degraded"
    MISSING = "missing"
    EXPIRED = "expired"


@dataclass(frozen=True)
class DataResult:
    value: float
    quality: DataQuality = DataQuality.NORMAL
    source: str = ""
    fetch_timestamp: float = 0.0
    error_message: Optional[str] = None


@dataclass(frozen=True)
class OptionInstrument:
    underlying: str
    expiry_date: str
    strike: float
    option_type: str

    def __post_init__(self):
        if self.option_type not in ("call", "put"):
            object.__setattr__(self, 'option_type', "put")


@dataclass(frozen=True)
class IVResult:
    instrument_name: str
    timestamp: float
    iv: float
    delta: float
    dte: int
    option_type: str
    converged: bool = True
    method: str = "newton_raphson"


@dataclass(frozen=True)
class DeribitOptionTick:
    timestamp: float
    instrument_name: str
    underlying_price: float
    strike: float
    option_type: str
    expiry_ts: float
    mark_price: float
    best_bid: float
    best_ask: float
    open_interest: float = 0.0