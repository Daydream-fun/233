from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.api_gateway import app, _live_config, _auth_service
from httpx import AsyncClient, ASGITransport


class TestAPIGatewayEncryptedKeyStorage:
    @pytest.mark.asyncio
    async def test_config_with_exchange_keys_encrypts(self):
        _auth_service.register_user("admin", "admin")
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("src.infrastructure.api_gateway._live_config", new_callable=dict) as mock_config:
                mock_config.update({
                    "redis_host": "localhost",
                    "redis_port": 6379,
                    "redis_password": None,
                    "exchange_api_keys": {"okx": {"configured": False, "verified": False}},
                    "data_density": "high",
                    "contrast_level": "deep",
                    "audio_alerts": False,
                })

                with patch("src.infrastructure.secret_store.EncryptedFileStore") as MockStore:
                    mock_store_instance = MagicMock()
                    MockStore.return_value = mock_store_instance

                    transport = ASGITransport(app=app)
                    async with AsyncClient(transport=transport, base_url="http://test") as client:
                        login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                        token = login_resp.json()["access_token"]
                        response = await client.put(
                            "/api/v1/config",
                            json={
                                "exchange_api_keys": {
                                    "exchange": "okx",
                                    "api_key": "test_key",
                                    "secret": "test_secret",
                                    "passphrase": "test_pass",
                                }
                            },
                            headers={"Authorization": f"Bearer {token}"},
                        )

                    mock_store_instance.set_exchange_credentials.assert_called_once_with(
                        exchange="okx",
                        api_key="test_key",
                        secret="test_secret",
                        passphrase="test_pass",
                    )

    @pytest.mark.asyncio
    async def test_config_without_exchange_keys_no_encrypt(self):
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.secret_store.EncryptedFileStore") as MockStore:
            mock_store_instance = MagicMock()
            MockStore.return_value = mock_store_instance

            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                token = login_resp.json()["access_token"]
                response = await client.put(
                    "/api/v1/config",
                    json={"data_density": "low"},
                    headers={"Authorization": f"Bearer {token}"},
                )

            MockStore.assert_not_called()


class TestAPIGatewayStartEndpoint:
    @pytest.mark.asyncio
    async def test_start_publishes_redis_signal(self):
        _auth_service.register_user("admin", "admin")
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=True)
        mock_redis.publish = AsyncMock(return_value=1)

        with patch("src.infrastructure.api_gateway._get_redis", return_value=mock_redis):
            with patch("src.infrastructure.api_gateway._redis_available", True):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                    token = login_resp.json()["access_token"]
                    response = await client.post("/api/v1/start", headers={"Authorization": f"Bearer {token}"})

                assert response.status_code == 200
                data = response.json()
                assert data["ok"] is True
                assert data["signal"] == "system:start"
                mock_redis.publish.assert_called_once()
                call_args = mock_redis.publish.call_args
                assert call_args[0][0] == "system:start"
                published = json.loads(call_args[0][1])
                assert published["action"] == "start"

    @pytest.mark.asyncio
    async def test_start_no_redis_fails(self):
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.api_gateway._get_redis", return_value=None):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                token = login_resp.json()["access_token"]
                response = await client.post("/api/v1/start", headers={"Authorization": f"Bearer {token}"})

            assert response.status_code == 200
            data = response.json()
            assert data["ok"] is False


class TestAPIGatewayGreeksFromRedis:
    @pytest.mark.asyncio
    async def test_greeks_reads_from_redis(self):
        _auth_service.register_user("admin", "admin")
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=True)
        greeks_data = json.dumps({
            "schema_version": "1.0",
            "payload": {"delta": [0.5], "gamma": [0.01], "theta": [-0.1], "vega": [10.0]},
            "timestamp": time.time(),
        })
        mock_redis.get = AsyncMock(return_value=greeks_data)

        with patch("src.infrastructure.api_gateway._get_redis", return_value=mock_redis):
            with patch("src.infrastructure.api_gateway._redis_available", True):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                    token = login_resp.json()["access_token"]
                    response = await client.get("/api/v1/greeks", headers={"Authorization": f"Bearer {token}"})

                assert response.status_code == 200
                data = response.json()
                assert "delta" in data

    @pytest.mark.asyncio
    async def test_greeks_no_redis_returns_empty(self):
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.api_gateway._get_redis", return_value=None):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                token = login_resp.json()["access_token"]
                response = await client.get("/api/v1/greeks", headers={"Authorization": f"Bearer {token}"})

            assert response.status_code == 200
            assert response.json() == {}

    @pytest.mark.asyncio
    async def test_option_chain_reads_from_redis(self):
        _auth_service.register_user("admin", "admin")
        mock_redis = AsyncMock()
        mock_redis.ping = AsyncMock(return_value=True)
        chain_data = json.dumps({
            "schema_version": "1.0",
            "payload": [{"symbol": "BTC-100000-P", "strike": 100000}],
            "timestamp": time.time(),
        })
        mock_redis.get = AsyncMock(return_value=chain_data)

        with patch("src.infrastructure.api_gateway._get_redis", return_value=mock_redis):
            with patch("src.infrastructure.api_gateway._redis_available", True):
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                    token = login_resp.json()["access_token"]
                    response = await client.get("/api/v1/option-chain", headers={"Authorization": f"Bearer {token}"})

                assert response.status_code == 200
                data = response.json()
                assert isinstance(data, list)
                assert len(data) == 1

    @pytest.mark.asyncio
    async def test_option_chain_no_redis_returns_empty(self):
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.api_gateway._get_redis", return_value=None):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                token = login_resp.json()["access_token"]
                response = await client.get("/api/v1/option-chain", headers={"Authorization": f"Bearer {token}"})

            assert response.status_code == 200
            assert response.json() == []


class TestAPIGatewayNoBSImport:
    def test_no_bs_pricer_import(self):
        import src.infrastructure.api_gateway as gw_mod
        source = open(gw_mod.__file__, "r", encoding="utf-8").read()
        assert "BlackScholesPricer" not in source
        assert "bs_pricer" not in source