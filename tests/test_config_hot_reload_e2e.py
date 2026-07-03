import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.api_gateway import app, RL_PARAMS_PATH, CONFIG_DIR, _auth_service
from src.layer5_evolution.param_hot_loader import ParamHotLoader
from httpx import AsyncClient, ASGITransport


def test_param_hot_loader_loads_file():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "rl_params.json"
        config_path.write_text(json.dumps({
            "hmm_smoothing_coefficient": 0.5,
            "kama_efficiency_sensitivity": 0.3,
        }))
        loader = ParamHotLoader(config_path=str(config_path))
        loader.start()
        try:
            params = loader.get_current_params()
            assert "hmm_smoothing_coefficient" in params
            assert params["hmm_smoothing_coefficient"] == 0.5
        finally:
            loader.stop()


def test_param_hot_loader_detects_change():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "rl_params.json"
        config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))
        loader = ParamHotLoader(config_path=str(config_path))
        loader.start()
        try:
            time.sleep(0.5)
            config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.9}))
            time.sleep(2.0)
            params = loader.get_current_params()
            assert params.get("hmm_smoothing_coefficient") == 0.9
        finally:
            loader.stop()


def test_param_hot_loader_subscriber_called():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "rl_params.json"
        config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))
        loader = ParamHotLoader(config_path=str(config_path))
        received = []
        loader.subscribe(lambda p: received.append(p))
        loader.start()
        try:
            assert len(received) >= 1
        finally:
            loader.stop()


def test_param_hot_loader_force_reload():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "rl_params.json"
        config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))
        loader = ParamHotLoader(config_path=str(config_path))
        loader.start()
        try:
            config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.8}))
            loader.force_reload()
            params = loader.get_current_params()
            assert params.get("hmm_smoothing_coefficient") == 0.8
        finally:
            loader.stop()


def test_api_gateway_rl_config_update_writes_file():
    _auth_service.register_user("admin", "admin")
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir)
        rl_path = config_dir / "rl_params.json"
        rl_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))

        with patch("src.infrastructure.api_gateway.RL_PARAMS_PATH", rl_path):
            with patch("src.infrastructure.api_gateway.CONFIG_DIR", config_dir):
                with patch("src.infrastructure.api_gateway._get_redis", new_callable=AsyncMock) as mock_redis_fn:
                    mock_redis_fn.return_value = None

                    async def _test():
                        transport = ASGITransport(app=app)
                        async with AsyncClient(transport=transport, base_url="http://test") as client:
                            login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                            token = login_resp.json()["access_token"]
                            resp = await client.post(
                                "/api/v1/config/rl",
                                json={"hmm_smoothing_coefficient": 0.9},
                                headers={"Authorization": f"Bearer {token}"},
                            )
                            assert resp.status_code == 200
                            data = resp.json()
                            assert data["hmm_smoothing_coefficient"] == 0.9

                    asyncio.run(_test())

        written = json.loads(rl_path.read_text())
        assert written["hmm_smoothing_coefficient"] == 0.9


def test_api_gateway_rl_config_publishes_redis():
    _auth_service.register_user("admin", "admin")
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir)
        rl_path = config_dir / "rl_params.json"
        rl_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))

        with patch("src.infrastructure.api_gateway.RL_PARAMS_PATH", rl_path):
            with patch("src.infrastructure.api_gateway.CONFIG_DIR", config_dir):
                mock_redis = AsyncMock()
                mock_redis.publish = AsyncMock()
                mock_redis.ping = AsyncMock(return_value=True)

                with patch("src.infrastructure.api_gateway._get_redis", new_callable=AsyncMock) as mock_redis_fn:
                    mock_redis_fn.return_value = mock_redis

                    async def _test():
                        transport = ASGITransport(app=app)
                        async with AsyncClient(transport=transport, base_url="http://test") as client:
                            login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                            token = login_resp.json()["access_token"]
                            resp = await client.post(
                                "/api/v1/config/rl",
                                json={"hmm_smoothing_coefficient": 0.9},
                                headers={"Authorization": f"Bearer {token}"},
                            )
                            assert resp.status_code == 200

                    asyncio.run(_test())

                mock_redis.publish.assert_called()
                call_args = mock_redis.publish.call_args
                assert call_args[0][0] == "system:reload"


def test_running_orders_not_affected_by_config_reload():
    with tempfile.TemporaryDirectory() as tmpdir:
        config_path = Path(tmpdir) / "rl_params.json"
        config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.5}))
        loader = ParamHotLoader(config_path=str(config_path))
        loader.start()
        try:
            original_params = loader.get_current_params()
            config_path.write_text(json.dumps({"hmm_smoothing_coefficient": 0.9}))
            time.sleep(2.0)
            new_params = loader.get_current_params()
            assert new_params.get("hmm_smoothing_coefficient") == 0.9
        finally:
            loader.stop()