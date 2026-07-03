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


_VALID_HEALTH_STATES = frozenset({"healthy", "degraded", "down", "critical"})


def _validate_health_state(value: str, name: str) -> str:
    if value not in _VALID_HEALTH_STATES:
        warnings.warn(f"{name}='{value}' invalid, defaulted to 'down'")
        return "down"
    return value


@dataclass(frozen=True)
class HealthStatus:
    schema_version: str = "1.0"
    timestamp: float = 0.0
    data_ingestion: str = "healthy"
    hmm_engine: str = "healthy"
    strategy_engine: str = "healthy"
    execution_engine: str = "healthy"
    risk_monitor: str = "healthy"
    rl_engine: str = "healthy"
    latency_ms: float = 0.0
    uptime_seconds: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'timestamp', _clamp(self.timestamp, 0.0, math.inf, 'HealthStatus.timestamp'))
        object.__setattr__(self, 'data_ingestion', _validate_health_state(self.data_ingestion, 'HealthStatus.data_ingestion'))
        object.__setattr__(self, 'hmm_engine', _validate_health_state(self.hmm_engine, 'HealthStatus.hmm_engine'))
        object.__setattr__(self, 'strategy_engine', _validate_health_state(self.strategy_engine, 'HealthStatus.strategy_engine'))
        object.__setattr__(self, 'execution_engine', _validate_health_state(self.execution_engine, 'HealthStatus.execution_engine'))
        object.__setattr__(self, 'risk_monitor', _validate_health_state(self.risk_monitor, 'HealthStatus.risk_monitor'))
        object.__setattr__(self, 'rl_engine', _validate_health_state(self.rl_engine, 'HealthStatus.rl_engine'))
        object.__setattr__(self, 'latency_ms', _clamp(self.latency_ms, 0.0, math.inf, 'HealthStatus.latency_ms'))
        object.__setattr__(self, 'uptime_seconds', _clamp(self.uptime_seconds, 0.0, math.inf, 'HealthStatus.uptime_seconds'))