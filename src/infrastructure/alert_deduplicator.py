import time
from typing import Dict, Optional, Tuple


class AlertDeduplicator:
    def __init__(self, dedup_window_seconds: float = 300.0) -> None:
        self._window = dedup_window_seconds
        self._last_sent: Dict[str, float] = {}

    def should_send(self, alert_key: str) -> bool:
        now = time.time()
        last = self._last_sent.get(alert_key, 0.0)
        if now - last >= self._window:
            return True
        return False

    def record_sent(self, alert_key: str) -> None:
        self._last_sent[alert_key] = time.time()

    def clear(self) -> None:
        self._last_sent.clear()