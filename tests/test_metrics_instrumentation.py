from src.infrastructure.metrics import MetricsRegistry


def test_counter_increment():
    reg = MetricsRegistry()
    reg.inc_counter("test_counter")
    assert reg.get_counter("test_counter") == 1.0


def test_counter_increment_with_value():
    reg = MetricsRegistry()
    reg.inc_counter("test_counter", value=5.0)
    assert reg.get_counter("test_counter") == 5.0


def test_counter_with_labels():
    reg = MetricsRegistry()
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"})
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_option_chain"})
    assert reg.get_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"}) == 1.0
    assert reg.get_counter("avv_api_call_total", labels={"endpoint": "get_option_chain"}) == 1.0


def test_gauge_set():
    reg = MetricsRegistry()
    reg.set_gauge("test_gauge", 42.0)
    assert reg.get_gauge("test_gauge") == 42.0


def test_gauge_overwrite():
    reg = MetricsRegistry()
    reg.set_gauge("test_gauge", 42.0)
    reg.set_gauge("test_gauge", 99.0)
    assert reg.get_gauge("test_gauge") == 99.0


def test_histogram_observe():
    reg = MetricsRegistry()
    for v in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]:
        reg.observe_histogram("test_hist", v)
    stats = reg.get_histogram_stats("test_hist")
    assert stats["count"] == 10
    assert abs(stats["sum"] - 5.5) < 0.01
    assert abs(stats["avg"] - 0.55) < 0.01


def test_histogram_empty():
    reg = MetricsRegistry()
    stats = reg.get_histogram_stats("nonexistent")
    assert stats["count"] == 0


def test_format_prometheus_counters():
    reg = MetricsRegistry()
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"})
    output = reg.format_prometheus()
    assert "# TYPE avv_api_call_total counter" in output
    assert 'avv_api_call_total{endpoint="get_orderbook"}' in output


def test_format_prometheus_gauges():
    reg = MetricsRegistry()
    reg.set_gauge("avv_uptime_seconds", 123.45)
    output = reg.format_prometheus()
    assert "# TYPE avv_uptime_seconds gauge" in output


def test_format_prometheus_histograms():
    reg = MetricsRegistry()
    for v in [0.1, 0.5, 0.9]:
        reg.observe_histogram("avv_order_latency_seconds", v)
    output = reg.format_prometheus()
    assert "# TYPE avv_order_latency_seconds summary" in output
    assert "avv_order_latency_seconds_count" in output
    assert "avv_order_latency_seconds_sum" in output


def test_execution_engine_v2_latency_histogram():
    reg = MetricsRegistry()
    reg.observe_histogram("avv_order_latency_seconds", 0.05)
    reg.observe_histogram("avv_order_latency_seconds", 0.15)
    reg.observe_histogram("avv_order_latency_seconds", 0.25)
    stats = reg.get_histogram_stats("avv_order_latency_seconds")
    assert stats["count"] == 3
    assert abs(stats["avg"] - 0.15) < 0.01


def test_okx_adapter_counter():
    reg = MetricsRegistry()
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"})
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"})
    reg.inc_counter("avv_api_call_total", labels={"endpoint": "get_option_chain"})
    assert reg.get_counter("avv_api_call_total", labels={"endpoint": "get_orderbook"}) == 2.0
    assert reg.get_counter("avv_api_call_total", labels={"endpoint": "get_option_chain"}) == 1.0


def test_collect_returns_all():
    reg = MetricsRegistry()
    reg.inc_counter("c1")
    reg.set_gauge("g1", 1.0)
    reg.observe_histogram("h1", 0.5)
    data = reg.collect()
    assert "counters" in data
    assert "gauges" in data
    assert "histograms" in data
    assert "uptime_seconds" in data