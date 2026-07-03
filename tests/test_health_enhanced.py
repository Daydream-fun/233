from src.infrastructure.health_check import HealthCheck
from src.models.health import HealthStatus


def test_check_returns_health_status():
    hc = HealthCheck()
    status = hc.check()
    assert isinstance(status, HealthStatus)


def test_default_all_healthy():
    hc = HealthCheck()
    status = hc.check()
    assert status.data_ingestion == "healthy"
    assert status.hmm_engine == "healthy"
    assert status.strategy_engine == "healthy"
    assert status.execution_engine == "healthy"
    assert status.risk_monitor == "healthy"
    assert status.rl_engine == "healthy"


def test_set_module_status_degraded():
    hc = HealthCheck()
    hc.set_module_status("execution_engine", "degraded")
    status = hc.check()
    assert status.execution_engine == "degraded"


def test_set_module_status_down():
    hc = HealthCheck()
    hc.set_module_status("hmm_engine", "down")
    status = hc.check()
    assert status.hmm_engine == "down"


def test_set_module_status_critical():
    hc = HealthCheck()
    hc.set_module_status("risk_control", "critical")
    status = hc.check()
    assert status.risk_monitor == "critical"


def test_set_module_status_invalid_defaults_to_down():
    hc = HealthCheck()
    hc.set_module_status("execution_engine", "invalid_state")
    status = hc.check()
    assert status.execution_engine == "down"


def test_uptime_positive():
    hc = HealthCheck()
    status = hc.check()
    assert status.uptime_seconds >= 0.0


def test_get_status_dict():
    hc = HealthCheck()
    hc.set_module_status("data_ingestion", "degraded")
    d = hc.get_status_dict()
    assert d["data_ingestion"] == "degraded"
    assert "latency_ms" in d


def test_check_latency():
    hc = HealthCheck()
    import time
    start = time.time()
    time.sleep(0.01)
    hc.check_latency(start)
    assert hc._last_latency_ms > 0


def test_health_endpoint_with_redis_mock():
    from unittest.mock import AsyncMock, patch, MagicMock
    from src.infrastructure.api_gateway import app
    from httpx import AsyncClient, ASGITransport

    async def _test():
        with patch("src.infrastructure.api_gateway._get_redis") as mock_redis_fn:
            mock_redis = AsyncMock()
            mock_redis.ping = AsyncMock(return_value=True)
            mock_redis_fn.return_value = mock_redis
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/health")
                assert resp.status_code == 200
                data = resp.json()
                assert data["status"] == "ok"
                assert data["redis"] == "connected"

    import asyncio
    asyncio.run(_test())


def test_health_endpoint_redis_disconnected():
    from unittest.mock import AsyncMock, patch
    from src.infrastructure.api_gateway import app
    from httpx import AsyncClient, ASGITransport

    async def _test():
        with patch("src.infrastructure.api_gateway._get_redis") as mock_redis_fn:
            mock_redis_fn.return_value = None
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/health")
                assert resp.status_code == 200
                data = resp.json()
                assert data["redis"] == "disconnected"

    import asyncio
    asyncio.run(_test())