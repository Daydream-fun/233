from __future__ import annotations

import time
from collections import defaultdict
from typing import Any, Dict, List, Optional

import structlog

logger = structlog.get_logger("avv2.metrics")


class MetricsRegistry:

    def __init__(self) -> None:
        self._counters: Dict[str, float] = defaultdict(float)
        self._gauges: Dict[str, float] = defaultdict(float)
        self._histograms: Dict[str, List[float]] = defaultdict(list)
        self._start_time = time.time()

    def inc_counter(self, name: str, value: float = 1.0, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels)
        self._counters[key] += value

    def set_gauge(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels)
        self._gauges[key] = value

    def observe_histogram(self, name: str, value: float, labels: Optional[Dict[str, str]] = None) -> None:
        key = self._make_key(name, labels)
        self._histograms[key].append(value)
        if len(self._histograms[key]) > 10000:
            self._histograms[key] = self._histograms[key][-5000:]

    def get_counter(self, name: str, labels: Optional[Dict[str, str]] = None) -> float:
        key = self._make_key(name, labels)
        return self._counters.get(key, 0.0)

    def get_gauge(self, name: str, labels: Optional[Dict[str, str]] = None) -> float:
        key = self._make_key(name, labels)
        return self._gauges.get(key, 0.0)

    def get_histogram_stats(self, name: str, labels: Optional[Dict[str, str]] = None) -> Dict[str, float]:
        key = self._make_key(name, labels)
        values = self._histograms.get(key, [])
        if not values:
            return {"count": 0, "sum": 0.0, "avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0}
        sorted_vals = sorted(values)
        n = len(sorted_vals)
        return {
            "count": n,
            "sum": sum(sorted_vals),
            "avg": sum(sorted_vals) / n,
            "p50": sorted_vals[int(n * 0.5)],
            "p95": sorted_vals[int(n * 0.95)],
            "p99": sorted_vals[int(n * 0.99)],
        }

    def collect(self) -> Dict[str, Any]:
        uptime = time.time() - self._start_time
        return {
            "uptime_seconds": uptime,
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {
                k: self.get_histogram_stats(k.split("{")[0])
                for k in self._histograms
            },
        }

    def format_prometheus(self) -> str:
        lines = []
        lines.append(f"# AVV 3.0 Metrics")
        lines.append(f"# TYPE avv_uptime_seconds gauge")
        lines.append(f"avv_uptime_seconds {time.time() - self._start_time:.2f}")

        for key, value in sorted(self._counters.items()):
            name, labels_str = self._parse_key(key)
            lines.append(f"# TYPE {name} counter")
            if labels_str:
                lines.append(f"{name}{{{labels_str}}} {value:.2f}")
            else:
                lines.append(f"{name} {value:.2f}")

        for key, value in sorted(self._gauges.items()):
            name, labels_str = self._parse_key(key)
            lines.append(f"# TYPE {name} gauge")
            if labels_str:
                lines.append(f"{name}{{{labels_str}}} {value:.2f}")
            else:
                lines.append(f"{name} {value:.2f}")

        for key in sorted(self._histograms.keys()):
            name, labels_str = self._parse_key(key)
            stats = self.get_histogram_stats(name)
            lines.append(f"# TYPE {name} summary")
            for quantile, val in [("0.5", stats["p50"]), ("0.95", stats["p95"]), ("0.99", stats["p99"])]:
                if labels_str:
                    lines.append(f'{name}{{{labels_str},quantile="{quantile}"}} {val:.6f}')
                else:
                    lines.append(f'{name}{{quantile="{quantile}"}} {val:.6f}')
            lines.append(f"{name}_count {stats['count']}")
            lines.append(f"{name}_sum {stats['sum']:.6f}")

        return "\n".join(lines) + "\n"

    @staticmethod
    def _make_key(name: str, labels: Optional[Dict[str, str]] = None) -> str:
        if not labels:
            return name
        label_parts = [f'{k}="{v}"' for k, v in sorted(labels.items())]
        return f"{name}{{{','.join(label_parts)}}}"

    @staticmethod
    def _parse_key(key: str) -> tuple[str, str]:
        if "{" not in key:
            return key, ""
        name = key.split("{")[0]
        labels_str = key.split("{")[1].rstrip("}")
        return name, labels_str


registry = MetricsRegistry()