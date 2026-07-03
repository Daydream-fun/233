from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.main import AVV2Orchestrator


@pytest.fixture
def orchestrator():
    with patch("src.main.load_settings") as mock_load:
        mock_settings = MagicMock()
        mock_settings.redis.host = "localhost"
        mock_settings.redis.port = 6379
        mock_settings.redis.db = 0
        mock_settings.redis.password = None
        mock_settings.persistence.sqlite_path = ":memory:"
        mock_settings.persistence.parquet_dir = "/tmp/parquet"
        mock_settings.persistence.audit_log_dir = None
        mock_settings.persistence.data_retention_days = 180
        mock_settings.persistence.audit_retention_days = 90
        mock_settings.system.log_level = "INFO"
        mock_settings.data_ingestion.spot_symbol = "BTC/USDT"
        mock_settings.data_ingestion.fetch_interval_seconds = 60
        mock_settings.data_ingestion.max_fetch_time_seconds = 5
        mock_settings.data_ingestion.retry_delays = [1, 2, 4]
        mock_settings.hmm.n_components = 4
        mock_settings.hmm.inference_interval_hours = 4
        mock_settings.hmm.max_iterations = 500
        mock_settings.hmm.convergence_tolerance = 1e-6
        mock_settings.hmm.model_path = "/tmp/hmm.pkl"
        mock_settings.hmm.kama_period = 10
        mock_settings.hmm.kama_fast_period = 2
        mock_settings.hmm.kama_slow_period = 30
        mock_settings.strategy.confidence_threshold = 0.75
        mock_settings.rl.ppo_learning_rate = 3e-4
        mock_settings.rl.total_timesteps = 100
        mock_settings.rl.param_file = "/tmp/rl_params.json"
        mock_settings.rl.optimization_interval_days = 7
        mock_load.return_value = mock_settings

        orch = AVV2Orchestrator()
        return orch


class TestKillSwitch:

    @pytest.mark.asyncio
    async def test_kill_switch_triggers_shutdown(self, orchestrator):
        with patch("src.main.RedisStateBus") as mock_redis_cls, \
             patch("src.main.PersistenceStore") as mock_persist_cls, \
             patch("src.main.AuditLogger") as mock_audit_cls, \
             patch("src.main.HealthCheck") as mock_health_cls, \
             patch("src.main.EventBus") as mock_event_cls:

            mock_redis = MagicMock()
            mock_redis.is_connected = False
            mock_redis_cls.return_value = mock_redis

            mock_persist = MagicMock()
            mock_persist_cls.return_value = mock_persist

            mock_audit = MagicMock()
            mock_audit_cls.return_value = mock_audit

            mock_health = MagicMock()
            mock_health_cls.return_value = mock_health

            mock_event = MagicMock()
            mock_event_cls.return_value = mock_event

            orchestrator._init_infrastructure()

            orchestrator._running = True
            orchestrator._shutdown_event = asyncio.Event()

            await orchestrator._handle_system_message("system:kill_switch", {})

            assert orchestrator._running is False


class TestReload:

    @pytest.mark.asyncio
    async def test_reload_triggers_param_hot_reload(self, orchestrator):
        with patch("src.main.RedisStateBus") as mock_redis_cls, \
             patch("src.main.PersistenceStore") as mock_persist_cls, \
             patch("src.main.AuditLogger") as mock_audit_cls, \
             patch("src.main.HealthCheck") as mock_health_cls, \
             patch("src.main.EventBus") as mock_event_cls:

            mock_redis = MagicMock()
            mock_redis.is_connected = False
            mock_redis_cls.return_value = mock_redis

            mock_persist = MagicMock()
            mock_persist_cls.return_value = mock_persist

            mock_audit = MagicMock()
            mock_audit_cls.return_value = mock_audit

            mock_health = MagicMock()
            mock_health_cls.return_value = mock_health

            mock_event = MagicMock()
            mock_event_cls.return_value = mock_event

            orchestrator._init_infrastructure()
            orchestrator._init_layers()

            mock_param_loader = MagicMock()
            mock_param_loader.force_reload.return_value = None
            mock_param_loader.get_current_params.return_value = {"sharpe_ratio": 1.5}
            orchestrator._param_hot_loader = mock_param_loader

            mock_rl_optimizer = MagicMock()
            orchestrator._rl_optimizer = mock_rl_optimizer

            with patch("src.main.ParameterMoat") as mock_moat_cls:
                mock_moat = MagicMock()
                mock_moat.enforce.return_value = {"sharpe_ratio": 1.5}
                mock_moat_cls.return_value = mock_moat

                await orchestrator._handle_system_message("system:reload", {})

                mock_param_loader.force_reload.assert_called_once()
                mock_rl_optimizer.set_current_params.assert_called_once()


class TestConfigUpdated:

    @pytest.mark.asyncio
    async def test_config_updated_updates_live_settings(self, orchestrator):
        orchestrator._live_settings = {"old_key": "old_value"}

        new_config = {"new_key": "new_value", "max_margin_ratio": 0.12}
        await orchestrator._handle_system_message("system:config_updated", new_config)

        assert orchestrator._live_settings.get("new_key") == "new_value"


class TestStartupSelfTestIntegration:

    @pytest.mark.asyncio
    async def test_startup_self_test_failure_refuses_run(self, orchestrator):
        with patch("src.main.RedisStateBus") as mock_redis_cls, \
             patch("src.main.PersistenceStore") as mock_persist_cls, \
             patch("src.main.AuditLogger") as mock_audit_cls, \
             patch("src.main.HealthCheck") as mock_health_cls, \
             patch("src.main.EventBus") as mock_event_cls, \
             patch("src.main.StartupSelfTest") as mock_sst_cls:

            mock_redis = MagicMock()
            mock_redis.is_connected = False
            mock_redis_cls.return_value = mock_redis

            mock_persist = MagicMock()
            mock_persist_cls.return_value = mock_persist

            mock_audit = MagicMock()
            mock_audit_cls.return_value = mock_audit

            mock_health = MagicMock()
            mock_health_cls.return_value = mock_health

            mock_event = MagicMock()
            mock_event_cls.return_value = mock_event

            from src.infrastructure.startup_self_test import StartupCheckResult, CheckStepResult
            mock_sst = MagicMock()
            mock_sst.run_all_checks.return_value = StartupCheckResult(
                steps=[CheckStepResult(step_name="api_key_validation", passed=False, error_message="missing keys")],
                all_passed=False,
                degraded_mode=False,
            )
            mock_sst_cls.return_value = mock_sst

            orchestrator._init_infrastructure()
            orchestrator._init_layers()

            result = orchestrator._run_startup_check()
            assert result is False

    @pytest.mark.asyncio
    async def test_startup_self_test_success_allows_run(self, orchestrator):
        with patch("src.main.RedisStateBus") as mock_redis_cls, \
             patch("src.main.PersistenceStore") as mock_persist_cls, \
             patch("src.main.AuditLogger") as mock_audit_cls, \
             patch("src.main.HealthCheck") as mock_health_cls, \
             patch("src.main.EventBus") as mock_event_cls, \
             patch("src.main.StartupSelfTest") as mock_sst_cls:

            mock_redis = MagicMock()
            mock_redis.is_connected = False
            mock_redis_cls.return_value = mock_redis

            mock_persist = MagicMock()
            mock_persist_cls.return_value = mock_persist

            mock_audit = MagicMock()
            mock_audit_cls.return_value = mock_audit

            mock_health = MagicMock()
            mock_health_cls.return_value = mock_health

            mock_event = MagicMock()
            mock_event_cls.return_value = mock_event

            from src.infrastructure.startup_self_test import StartupCheckResult, CheckStepResult
            mock_sst = MagicMock()
            mock_sst.run_all_checks.return_value = StartupCheckResult(
                steps=[CheckStepResult(step_name="redis_connectivity", passed=True)],
                all_passed=True,
                degraded_mode=False,
            )
            mock_sst_cls.return_value = mock_sst

            orchestrator._init_infrastructure()
            orchestrator._init_layers()

            result = orchestrator._run_startup_check()
            assert result is True