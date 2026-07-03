from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.infrastructure.auth import AuthService
from src.infrastructure.metrics import MetricsRegistry
from src.infrastructure.secret_store import (
    CompositeSecretStore,
    EncryptedFileStore,
    EnvSecretStore,
)


class TestAuthService:
    def test_register_and_authenticate(self):
        auth = AuthService()
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        assert token is not None
        assert token.access_token
        assert token.refresh_token
        assert token.token_type == "Bearer"

    def test_authenticate_wrong_password(self):
        auth = AuthService()
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "wrongpass")
        assert token is None

    def test_authenticate_unknown_user(self):
        auth = AuthService()
        token = auth.authenticate("nobody", "testpass")
        assert token is None

    def test_validate_valid_token(self):
        auth = AuthService()
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        username = auth.validate_token(token.access_token)
        assert username == "testuser"

    def test_validate_expired_token(self):
        auth = AuthService(token_ttl=0)
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        time.sleep(0.01)
        username = auth.validate_token(token.access_token)
        assert username is None

    def test_validate_invalid_token(self):
        auth = AuthService()
        username = auth.validate_token("invalid_token")
        assert username is None

    def test_refresh_token(self):
        auth = AuthService()
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        new_token = auth.refresh_access_token(token.refresh_token)
        assert new_token is not None
        assert new_token.access_token != token.access_token
        old_valid = auth.validate_token(token.access_token)
        assert old_valid == "testuser"

    def test_refresh_expired_token(self):
        auth = AuthService(refresh_ttl=0)
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        time.sleep(0.01)
        new_token = auth.refresh_access_token(token.refresh_token)
        assert new_token is None

    def test_revoke_token(self):
        auth = AuthService()
        auth.register_user("testuser", "testpass")
        token = auth.authenticate("testuser", "testpass")
        assert auth.revoke_token(token.access_token) is True
        assert auth.validate_token(token.access_token) is None

    def test_revoke_nonexistent_token(self):
        auth = AuthService()
        assert auth.revoke_token("nonexistent") is False


class TestMetricsRegistry:
    def test_counter_increment(self):
        reg = MetricsRegistry()
        reg.inc_counter("requests")
        assert reg.get_counter("requests") == 1.0
        reg.inc_counter("requests", 5.0)
        assert reg.get_counter("requests") == 6.0

    def test_counter_with_labels(self):
        reg = MetricsRegistry()
        reg.inc_counter("requests", labels={"method": "GET"})
        reg.inc_counter("requests", labels={"method": "POST"})
        assert reg.get_counter("requests", labels={"method": "GET"}) == 1.0
        assert reg.get_counter("requests", labels={"method": "POST"}) == 1.0

    def test_gauge_set(self):
        reg = MetricsRegistry()
        reg.set_gauge("temperature", 23.5)
        assert reg.get_gauge("temperature") == 23.5
        reg.set_gauge("temperature", 24.0)
        assert reg.get_gauge("temperature") == 24.0

    def test_histogram_stats(self):
        reg = MetricsRegistry()
        for i in range(100):
            reg.observe_histogram("latency", float(i))
        stats = reg.get_histogram_stats("latency")
        assert stats["count"] == 100
        assert stats["p50"] >= 49
        assert stats["p95"] >= 94
        assert stats["p99"] >= 98

    def test_collect_returns_dict(self):
        reg = MetricsRegistry()
        reg.inc_counter("test_counter")
        reg.set_gauge("test_gauge", 42.0)
        result = reg.collect()
        assert "uptime_seconds" in result
        assert "counters" in result
        assert "gauges" in result

    def test_prometheus_format(self):
        reg = MetricsRegistry()
        reg.inc_counter("http_requests")
        reg.set_gauge("memory_usage", 75.0)
        output = reg.format_prometheus()
        assert "http_requests" in output
        assert "memory_usage" in output
        assert "TYPE" in output

    def test_histogram_truncation(self):
        reg = MetricsRegistry()
        for i in range(15000):
            reg.observe_histogram("big_hist", float(i))
        stats = reg.get_histogram_stats("big_hist")
        assert stats["count"] <= 10000


class TestEncryptedFileStore:
    def test_set_and_get(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            store.set("api_key", "my_secret_key")
            assert store.get("api_key") == "my_secret_key"

    def test_get_nonexistent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            assert store.get("nonexistent") is None

    def test_delete(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            store.set("api_key", "my_secret_key")
            assert store.delete("api_key") is True
            assert store.get("api_key") is None

    def test_delete_nonexistent(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            assert store.delete("nonexistent") is False

    def test_list_keys(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            store.set("key1", "val1")
            store.set("key2", "val2")
            keys = store.list_keys()
            assert "key1" in keys
            assert "key2" in keys

    def test_get_all(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            store.set("key1", "val1")
            store.set("key2", "val2")
            all_data = store.get_all()
            assert all_data["key1"] == "val1"
            assert all_data["key2"] == "val2"

    def test_exchange_credentials(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = EncryptedFileStore(secrets_dir=tmpdir)
            store.set_exchange_credentials("okx", "apikey123", "secret456", "pass789")
            creds = store.get_exchange_credentials("okx")
            assert creds["api_key"] == "apikey123"
            assert creds["secret"] == "secret456"
            assert creds["passphrase"] == "pass789"

    def test_persistence_across_instances(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store1 = EncryptedFileStore(secrets_dir=tmpdir)
            store1.set("api_key", "persistent_value")
            store2 = EncryptedFileStore(secrets_dir=tmpdir)
            assert store2.get("api_key") == "persistent_value"


class TestEnvSecretStore:
    def test_set_and_get(self):
        store = EnvSecretStore(prefix="TEST_AVV_")
        store.set("mykey", "myval")
        assert store.get("mykey") == "myval"
        store.delete("mykey")

    def test_get_nonexistent(self):
        store = EnvSecretStore(prefix="TEST_AVV_NONEXISTENT_")
        assert store.get("nothing") is None

    def test_list_keys(self):
        store = EnvSecretStore(prefix="TEST_AVV_LIST_")
        store.set("key1", "val1")
        store.set("key2", "val2")
        keys = store.list_keys()
        assert "key1" in keys
        assert "key2" in keys
        store.delete("key1")
        store.delete("key2")


class TestCompositeSecretStore:
    def test_fallback_to_second_store(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store1 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s1"))
            store2 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s2"))
            store2.set("fallback_key", "fallback_val")
            composite = CompositeSecretStore([store1, store2])
            assert composite.get("fallback_key") == "fallback_val"

    def test_first_store_takes_precedence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store1 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s1"))
            store2 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s2"))
            store1.set("key", "from_store1")
            store2.set("key", "from_store2")
            composite = CompositeSecretStore([store1, store2])
            assert composite.get("key") == "from_store1"

    def test_set_goes_to_first_store(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store1 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s1"))
            store2 = EncryptedFileStore(secrets_dir=os.path.join(tmpdir, "s2"))
            composite = CompositeSecretStore([store1, store2])
            composite.set("new_key", "new_val")
            assert store1.get("new_key") == "new_val"


class TestOKXAdapterNewMethods:
    def test_protocol_has_new_methods(self):
        from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
        required = [
            "cancel_all_orders", "get_order_detail", "get_open_orders",
            "get_positions_history", "get_account_config", "set_leverage",
            "get_option_instruments", "get_option_summary", "get_funding_rate",
            "get_mark_price", "get_ticker", "submit_algo_order",
            "cancel_algo_order", "get_mmp_config", "set_mmp_config",
            "reset_mmp", "subscribe_account", "subscribe_positions",
            "subscribe_orders",
        ]
        for method_name in required:
            assert hasattr(IOKXExchangeAPI, method_name), f"Missing method: {method_name}"

    def test_okx_adapter_has_is_connected(self):
        from src.layer1_ingestion.okx_adapter import OKXAdapter
        adapter = OKXAdapter.__new__(OKXAdapter)
        adapter._exchange = None
        assert adapter.is_connected is False


class TestOKXWSConnectorNewMethods:
    def test_has_private_channel_subscriptions(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        assert hasattr(connector, "subscribe_account")
        assert hasattr(connector, "subscribe_positions")
        assert hasattr(connector, "subscribe_orders")
        assert hasattr(connector, "subscribe_option_summary")
        assert hasattr(connector, "register_symbol_callback")

    def test_sandbox_private_url(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector(api_key="key", secret="sec", passphrase="pp", sandbox=True)
        assert connector._get_ws_url() == "wss://wspap.okx.com:8443/ws/v5/private?brokerId=9999"

    def test_subscribe_account_adds_channel(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        asyncio.run(connector.subscribe_account())
        assert any(sub.get("channel") == "account" for sub in connector._subscribed_channels)

    def test_subscribe_positions_adds_channel(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        asyncio.run(connector.subscribe_positions("BTC-USD"))
        assert any(sub.get("channel") == "positions" for sub in connector._subscribed_channels)

    def test_handle_login_success(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        data = {"event": "login", "code": "0"}
        connector._handle_message(data)

    def test_handle_login_failure(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        data = {"event": "login", "code": "60001", "msg": "Invalid sign"}
        connector._handle_message(data)

    def test_handle_account_channel(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        received = []
        connector.register_callback("account", received.append)
        data = {
            "arg": {"channel": "account"},
            "data": [{"totalEq": "100000"}],
        }
        connector._handle_message(data)
        assert len(received) == 1

    def test_handle_positions_channel(self):
        from src.layer1_ingestion.okx_ws_connector import OKXWebSocketConnector
        connector = OKXWebSocketConnector()
        received = []
        connector.register_callback("positions", received.append)
        data = {
            "arg": {"channel": "positions", "instType": "OPTION", "uly": "BTC-USD"},
            "data": [{"pos": "1"}],
        }
        connector._handle_message(data)
        assert len(received) == 1