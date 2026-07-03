import math
import warnings
from dataclasses import dataclass, field
from typing import Tuple

from src.models.enums import Regime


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
class ProbMatrix:
    p_panic: float = 0.25
    p_bull_trend: float = 0.25
    p_chop: float = 0.25
    p_bubble: float = 0.25
    low_confidence: bool = False
    inherited: bool = False

    def __post_init__(self):
        p_panic = _clamp(self.p_panic, 0.0, 1.0, 'ProbMatrix.p_panic')
        p_bull_trend = _clamp(self.p_bull_trend, 0.0, 1.0, 'ProbMatrix.p_bull_trend')
        p_chop = _clamp(self.p_chop, 0.0, 1.0, 'ProbMatrix.p_chop')
        p_bubble = _clamp(self.p_bubble, 0.0, 1.0, 'ProbMatrix.p_bubble')
        total = p_panic + p_bull_trend + p_chop + p_bubble
        if total < 1e-10:
            warnings.warn("ProbMatrix all probabilities zero, defaulted to uniform distribution")
            object.__setattr__(self, 'p_panic', 0.25)
            object.__setattr__(self, 'p_bull_trend', 0.25)
            object.__setattr__(self, 'p_chop', 0.25)
            object.__setattr__(self, 'p_bubble', 0.25)
        elif abs(total - 1.0) >= 1e-6:
            warnings.warn(f"ProbMatrix sum={total}, normalized to 1.0")
            object.__setattr__(self, 'p_panic', p_panic / total)
            object.__setattr__(self, 'p_bull_trend', p_bull_trend / total)
            object.__setattr__(self, 'p_chop', p_chop / total)
            object.__setattr__(self, 'p_bubble', p_bubble / total)
        else:
            object.__setattr__(self, 'p_panic', p_panic)
            object.__setattr__(self, 'p_bull_trend', p_bull_trend)
            object.__setattr__(self, 'p_chop', p_chop)
            object.__setattr__(self, 'p_bubble', p_bubble)


@dataclass(frozen=True)
class FeatureVector:
    schema_version: str = "1.0"
    returns: float = 0.0
    volatility: float = 0.0
    volume_ratio: float = 1.0
    funding_rate: float = 0.0
    obi: float = 0.0
    momentum: float = 0.0
    mvrv_zscore: float = 0.0
    treasury_yield_velocity: float = 0.0
    stablecoin_flow_velocity: float = 0.0
    nlp_sentiment_score: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'volatility', _clamp(self.volatility, 0.0, math.inf, 'FeatureVector.volatility'))
        object.__setattr__(self, 'volume_ratio', _clamp(self.volume_ratio, 0.0, math.inf, 'FeatureVector.volume_ratio'))
        object.__setattr__(self, 'funding_rate', _clamp(self.funding_rate, -1.0, 1.0, 'FeatureVector.funding_rate'))
        object.__setattr__(self, 'obi', _clamp(self.obi, -1.0, 1.0, 'FeatureVector.obi'))
        object.__setattr__(self, 'nlp_sentiment_score', _clamp(self.nlp_sentiment_score, -1.0, 1.0, 'FeatureVector.nlp_sentiment_score'))


@dataclass(frozen=True)
class RegimeOutput:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    current_regime: Regime = Regime.CHOP
    probabilities: ProbMatrix = field(default_factory=ProbMatrix)
    transition_matrix: Tuple[Tuple[float, ...], ...] = field(default_factory=lambda: (
        (0.25, 0.25, 0.25, 0.25),
        (0.25, 0.25, 0.25, 0.25),
        (0.25, 0.25, 0.25, 0.25),
        (0.25, 0.25, 0.25, 0.25),
    ))
    log_likelihood: float = 0.0
    confidence: float = 0.0
    intent_description: str = ""

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'RegimeOutput.timestamp'))
        object.__setattr__(self, 'confidence', _clamp(self.confidence, 0.0, 1.0, 'RegimeOutput.confidence'))
        normalized_rows = []
        needs_fix = False
        for row in self.transition_matrix:
            clamped = tuple(_clamp(v, 0.0, 1.0, 'transition_matrix_cell') for v in row)
            row_sum = sum(clamped)
            if row_sum < 1e-10:
                normalized_rows.append((0.25, 0.25, 0.25, 0.25))
                needs_fix = True
            elif abs(row_sum - 1.0) >= 1e-6:
                normalized_rows.append(tuple(v / row_sum for v in clamped))
                needs_fix = True
            else:
                normalized_rows.append(clamped)
        if needs_fix:
            warnings.warn("RegimeOutput.transition_matrix rows normalized to sum=1.0")
            object.__setattr__(self, 'transition_matrix', tuple(normalized_rows))