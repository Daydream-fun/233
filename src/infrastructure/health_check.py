import time
from abc import ABC, abstractmethod
from dataclasses import asdict
from typing import Dict

from src.models.health import HealthStatus


class IHealthCheck(ABC):

    @abstractmethod
    def check(self) -> HealthStatus:
        ...

    @abstractmethod
    def set_module_status(self, module: str, status: str) -> None:
        ...


_MODULE_FIELDS = {
    "data_ingestion": "data_ingestion",
    "hmm_engine": "hmm_engine",
    "execution_engine": "execution_engine",
    "rl_optimizer": "rl_engine",
    "nlp_service": "strategy_engine",
    "redis": "risk_monitor",
    "risk_control": "risk_monitor",
}

_VALID_STATES = frozenset({"healthy", "degraded", "down", "critical"})


class HealthCheck(IHealthCheck):

    def __init__(self) -> None:
        self._start_time = time.time()
        self._module_status: Dict[str, str] = {
            "data_ingestion": "healthy",
            "hmm_engine": "healthy",
            "strategy_engine": "healthy",
            "execution_engine": "healthy",
            "risk_monitor": "healthy",
            "rl_engine": "healthy",
        }

    def set_module_status(self, module: str, status: str) -> None:
        if status not in _VALID_STATES:
            status = "down"
        field_name = _MODULE_FIELDS.get(module)
        if field_name is not None:
            self._module_status[field_name] = status
        elif module in self._module_status:
            self._module_status[module] = status

    def check(self) -> HealthStatus:
        now = time.time()
        uptime = now - self._start_time
        return HealthStatus(
            schema_version="1.0",
            timestamp=now,
            data_ingestion=self._module_status.get("data_ingestion", "down"),
            hmm_engine=self._module_status.get("hmm_engine", "down"),
            strategy_engine=self._module_status.get("strategy_engine", "down"),
            execution_engine=self._module_status.get("execution_engine", "down"),
            risk_monitor=self._module_status.get("risk_monitor", "down"),
            rl_engine=self._module_status.get("rl_engine", "down"),
            latency_ms=0.0,
            uptime_seconds=uptime,
        )

    def check_latency(self, start_time: float) -> None:
        latency_ms = (time.time() - start_time) * 1000.0
        self._last_latency_ms = latency_ms

    def get_status_dict(self) -> dict:
        status = self.check()
        result = asdict(status)
        latency = getattr(self, "_last_latency_ms", 0.0)
        result["latency_ms"] = latency
        return result