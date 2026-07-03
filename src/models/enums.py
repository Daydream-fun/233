from enum import Enum


class DataQuality(str, Enum):
    NORMAL = "normal"
    DEGRADED = "degraded"
    EXPIRED = "expired"


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class StrategyType(str, Enum):
    VERTICAL_SPREAD = "vertical_spread"
    CALENDAR_SPREAD = "calendar_spread"
    RATIO_SPREAD = "ratio_spread"


class Regime(str, Enum):
    PANIC = "panic"
    BULL_TREND = "bull_trend"
    CHOP = "chop"
    BUBBLE = "bubble"


class ExecutionMode(str, Enum):
    MAKER = "maker"
    SNIPER = "sniper"