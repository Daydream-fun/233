import time
from typing import Any, Dict, Optional

from src.infrastructure.alert_deduplicator import AlertDeduplicator


class AlertRules:
    def __init__(self, deduplicator: AlertDeduplicator, redis_bus=None) -> None:
        self._dedup = deduplicator
        self._redis_bus = redis_bus

    def check_margin_ratio(self, margin_ratio: float) -> Optional[str]:
        if margin_ratio > 0.15:
            key = f"margin:CRITICAL:{margin_ratio:.4f}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("CRITICAL", "margin_ratio_exceeded", {"margin_ratio": margin_ratio, "threshold": 0.15})
                return "CRITICAL"
        elif margin_ratio > 0.12:
            key = f"margin:WARNING:{margin_ratio:.4f}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("WARNING", "margin_ratio_warning", {"margin_ratio": margin_ratio, "threshold": 0.12})
                return "WARNING"
        return None

    def check_portfolio_delta(self, delta: float) -> Optional[str]:
        if abs(delta) > 0.25:
            key = f"delta:WARNING:{delta:.4f}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("WARNING", "portfolio_delta_warning", {"delta": delta, "threshold": 0.25})
                return "WARNING"
        return None

    def check_doom_hedge_failures(self, consecutive_failures: int) -> Optional[str]:
        if consecutive_failures >= 7:
            key = f"doom_hedge:CRITICAL:{consecutive_failures}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("CRITICAL", "doom_hedge_failure_critical", {"consecutive_failures": consecutive_failures, "threshold": 7})
                return "CRITICAL"
        elif consecutive_failures >= 3:
            key = f"doom_hedge:WARNING:{consecutive_failures}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("WARNING", "doom_hedge_failure_warning", {"consecutive_failures": consecutive_failures, "threshold": 3})
                return "WARNING"
        return None

    def check_api_error_rate(self, error_rate: float) -> Optional[str]:
        if error_rate > 0.10:
            key = f"api_error:WARNING:{error_rate:.4f}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("WARNING", "api_error_rate_warning", {"error_rate": error_rate, "threshold": 0.10})
                return "WARNING"
        return None

    def check_order_latency(self, latency_seconds: float) -> Optional[str]:
        if latency_seconds > 1.0:
            key = f"order_latency:WARNING:{latency_seconds:.4f}"
            if self._dedup.should_send(key):
                self._dedup.record_sent(key)
                self._publish("WARNING", "order_latency_warning", {"latency_seconds": latency_seconds, "threshold": 1.0})
                return "WARNING"
        return None

    def _publish(self, level: str, alert_type: str, details: dict) -> None:
        if self._redis_bus is not None:
            try:
                self._redis_bus.publish("system:alert", {
                    "alert_level": level,
                    "alert_type": alert_type,
                    "details": details,
                    "timestamp": time.time(),
                })
            except Exception:
                pass