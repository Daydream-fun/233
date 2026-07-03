import math
import warnings
from dataclasses import dataclass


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
class RLParams:
    schema_version: str = "1.0"
    soft_update_tau: float = 0.1
    max_margin_ratio: float = 0.15
    max_delta_abs: float = 0.30
    learning_rate: float = 1e-3
    discount_factor: float = 0.99
    exploration_epsilon: float = 0.1
    batch_size: int = 64
    replay_buffer_size: int = 100000

    def __post_init__(self):
        object.__setattr__(self, 'soft_update_tau', _clamp(self.soft_update_tau, 0.0, 1.0, 'RLParams.soft_update_tau'))
        object.__setattr__(self, 'max_margin_ratio', _clamp(self.max_margin_ratio, 0.0, 1.0, 'RLParams.max_margin_ratio'))
        object.__setattr__(self, 'max_delta_abs', _clamp(self.max_delta_abs, 0.0, 1.0, 'RLParams.max_delta_abs'))
        object.__setattr__(self, 'learning_rate', _clamp(self.learning_rate, 1e-10, 1.0, 'RLParams.learning_rate'))
        object.__setattr__(self, 'discount_factor', _clamp(self.discount_factor, 0.0, 1.0, 'RLParams.discount_factor'))
        object.__setattr__(self, 'exploration_epsilon', _clamp(self.exploration_epsilon, 0.0, 1.0, 'RLParams.exploration_epsilon'))
        if self.batch_size < 1:
            object.__setattr__(self, 'batch_size', 1)
            warnings.warn("RLParams.batch_size < 1, truncated to 1")
        if self.replay_buffer_size < 1:
            object.__setattr__(self, 'replay_buffer_size', 1)
            warnings.warn("RLParams.replay_buffer_size < 1, truncated to 1")


@dataclass(frozen=True)
class RLUpdateRecord:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    loss: float = 0.0
    gradient_norm: float = 0.0
    learning_rate: float = 1e-3
    epsilon: float = 0.1
    episodes_seen: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'RLUpdateRecord.timestamp'))
        object.__setattr__(self, 'gradient_norm', _clamp(self.gradient_norm, 0.0, math.inf, 'RLUpdateRecord.gradient_norm'))
        object.__setattr__(self, 'learning_rate', _clamp(self.learning_rate, 1e-10, 1.0, 'RLUpdateRecord.learning_rate'))
        object.__setattr__(self, 'epsilon', _clamp(self.epsilon, 0.0, 1.0, 'RLUpdateRecord.epsilon'))
        if self.episodes_seen < 0:
            object.__setattr__(self, 'episodes_seen', 0)
            warnings.warn("RLUpdateRecord.episodes_seen < 0, truncated to 0")