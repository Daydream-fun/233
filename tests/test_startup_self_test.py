from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.infrastructure.health_check import HealthCheck
from src.infrastructure.redis_bus import _InMemoryFallback, RedisStateBus
from src.infrastructure.secret_store import EncryptedFileStore
from src.infrastructure.startup_self_test import (
    CheckStepResult,
    StartupCheckResult,
    StartupSelfTest,
)
from src.models.health import HealthStatus


class TestCheckStepResult:
    def test_creation(self):
        r = CheckStepResult(step_name="test", passed=True, error_message="", duration_ms=1.5)
        assert r.step_name == "test"
        assert r.passed is True
        assert r.duration_ms == 1.5

    def test_defaults(self):
        r = CheckStepResult(step_name="test", passed=False)
        assert r.error_message == ""
        assert r.duration_ms == 0.0


class TestStartupCheckResult:
    def test_all_passed(self):
        steps = [
            CheckStepResult(step_name="a", passed=True),
            CheckStepResult(step_name="b", passed=True),
        ]
        r = StartupCheckResult(steps=steps, all_passed=True, degraded_mode=False)
        assert r.all_passed is True
        assert r.degraded_mode is False

    def test_degraded(self):
        steps = [
            CheckStepResult(step_name="a", passed=True),
            CheckStepResult(step_name="b", passed=False, error_message="fail"),
        ]
        r = StartupCheckResult(steps=steps, all_passed=False, degraded_mode=True)
        assert r.degraded_mode is True


class TestStartupSelfTestAllPassed:
    def test_five_steps_all_pass(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "key",
            "secret": "sec",
            "passphrase": "pp",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(return_value={"account": "ok"})

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock(return_value=None)
        ws_connector.is_connected = MagicMock(return_value=True)

        health_check = MagicMock(spec=HealthCheck)
        health_status = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
            data_ingestion="healthy",
            hmm_engine="healthy",
            strategy_engine="healthy",
            execution_engine="healthy",
            risk_monitor="healthy",
            rl_engine="healthy",
        )
        health_check.check.return_value = health_status

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        assert result.all_passed is True
        assert result.degraded_mode is False
        assert len(result.steps) == 5
        assert all(s.passed for s in result.steps)

    def test_step_names(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(return_value={})

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock()
        ws_connector.is_connected = MagicMock(return_value=True)

        health_check = MagicMock(spec=HealthCheck)
        health_check.check.return_value = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
        )

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        expected_names = [
            "redis_connectivity",
            "api_key_validation",
            "okx_rest_connectivity",
            "okx_ws_connectivity",
            "layer_initialization",
        ]
        actual_names = [s.step_name for s in result.steps]
        assert actual_names == expected_names


class TestStartupSelfTestRedisDegraded:
    def test_redis_down_marks_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = False

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(return_value={})

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock()
        ws_connector.is_connected = MagicMock(return_value=True)

        health_check = MagicMock(spec=HealthCheck)
        health_check.check.return_value = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
        )

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[0].passed is False
        assert result.steps[0].step_name == "redis_connectivity"
        assert self_test.degraded is True
        assert self_test.fallback_bus is not None
        assert isinstance(self_test.fallback_bus, _InMemoryFallback)

    def test_redis_none_marks_degraded(self):
        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        self_test = StartupSelfTest(
            redis_bus=None,
            secret_store=secret_store,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[0].passed is False
        assert self_test.fallback_bus is not None

    def test_redis_exception_marks_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.side_effect = Exception("connection refused")

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[0].passed is False


class TestStartupSelfTestApiKeyMissing:
    def test_missing_api_key_refuses_live(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {}

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            dry_run=False,
        )
        result = self_test.run_all_checks()

        assert result.all_passed is False
        assert result.steps[1].passed is False
        assert "missing API keys" in result.steps[1].error_message

    def test_missing_partial_api_key_refuses(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "key",
            "secret": "",
            "passphrase": "pp",
        }

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            dry_run=False,
        )
        result = self_test.run_all_checks()

        assert result.all_passed is False
        assert result.steps[1].passed is False

    def test_missing_api_key_dry_run_passes(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {}

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            dry_run=True,
        )
        result = self_test.run_all_checks()

        assert result.steps[1].passed is True

    def test_no_secret_store_refuses_live(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=None,
            dry_run=False,
        )
        result = self_test.run_all_checks()

        assert result.all_passed is False
        assert result.steps[1].passed is False


class TestStartupSelfTestRestDegraded:
    def test_rest_timeout_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(side_effect=Exception("timeout"))

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock()
        ws_connector.is_connected = MagicMock(return_value=True)

        health_check = MagicMock(spec=HealthCheck)
        health_check.check.return_value = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
        )

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[2].passed is False
        assert result.steps[2].step_name == "okx_rest_connectivity"

    def test_no_okx_adapter_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=None,
        )
        result = self_test.run_all_checks()

        assert result.steps[2].passed is False


class TestStartupSelfTestWsDegraded:
    def test_ws_connect_fails_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(return_value={})

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock()
        ws_connector.is_connected = MagicMock(return_value=False)

        health_check = MagicMock(spec=HealthCheck)
        health_check.check.return_value = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
        )

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[3].passed is False


class TestStartupSelfTestLayerStatus:
    def test_layer_down_degraded(self):
        redis_bus = MagicMock(spec=RedisStateBus)
        redis_bus.is_connected = True
        redis_bus.get.return_value = None

        secret_store = MagicMock(spec=EncryptedFileStore)
        secret_store.get_exchange_credentials.return_value = {
            "api_key": "k",
            "secret": "s",
            "passphrase": "p",
        }

        okx_adapter = MagicMock()
        okx_adapter.get_account_config = AsyncMock(return_value={})

        ws_connector = MagicMock()
        ws_connector.connect = AsyncMock()
        ws_connector.is_connected = MagicMock(return_value=True)

        health_check = MagicMock(spec=HealthCheck)
        health_status = HealthStatus(
            schema_version="1.0",
            timestamp=time.time(),
            data_ingestion="down",
            hmm_engine="healthy",
            strategy_engine="healthy",
            execution_engine="healthy",
            risk_monitor="healthy",
            rl_engine="healthy",
        )
        health_check.check.return_value = health_status

        self_test = StartupSelfTest(
            redis_bus=redis_bus,
            secret_store=secret_store,
            okx_adapter=okx_adapter,
            ws_connector=ws_connector,
            health_check=health_check,
        )
        result = self_test.run_all_checks()

        assert result.degraded_mode is True
        assert result.steps[4].passed is False
        assert "data_ingestion=down" in result.steps[4].error_message