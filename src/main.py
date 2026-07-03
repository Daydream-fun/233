from __future__ import annotations

import asyncio
import multiprocessing
import os
import signal
import sys
import time
from dataclasses import asdict
from typing import Optional

import structlog

from src.infrastructure.audit_logger import AuditLogger
from src.infrastructure.config_loader import load_settings
from src.infrastructure.event_bus import EventBus
from src.infrastructure.health_check import HealthCheck
from src.infrastructure.persistence import PersistenceStore
from src.infrastructure.redis_bus import RedisStateBus
from src.infrastructure.l4_watchdog import L4Watchdog
from src.infrastructure.memory_monitor import MemoryMonitor
from src.infrastructure.startup_self_test import StartupSelfTest
from src.layer1_ingestion.data_ingestor import DataIngestor
from src.layer1_ingestion.okx_adapter import OKXAdapter
from src.infrastructure.secret_store import EncryptedFileStore
from src.layer2_hmm.feature_engineer import FeatureEngineer
from src.layer2_hmm.hmm_engine import HMMEngine
from src.layer2_hmm.regime_decider import RegimeDecider
from src.layer3_strategy.intent_generator import IntentGenerator
from src.layer4_execution.doom_hedge import DoomHedge, DoomHedgeManager
from src.layer4_execution.execution_engine import ExecutionEngineV2
from src.layer4_execution.flash_crash_detector import FlashCrashDetector
from src.layer4_execution.greeks_provider import GreeksProvider
from src.layer4_execution.l4_heartbeat_publisher import L4HeartbeatPublisher
from src.layer4_execution.loss_circuit_breaker import LossCircuitBreaker
from src.layer4_execution.margin_pre_checker import MarginPreChecker
from src.layer4_execution.mmp_status_guard import MMPStatusGuard
from src.layer4_execution.order_status_synchronizer import OrderStatusSynchronizer
from src.layer4_execution.roll_executor import RollExecutor
from src.layer4_execution.theta_gamma_cut import ThetaGammaCut
from src.layer5_evolution.param_hot_loader import ParamHotLoader
from src.layer5_evolution.parameter_moat import ParameterMoat
from src.layer5_evolution.rl_optimizer import RLOptimizer
from src.models.enums import OrderSide
from src.models.hmm_state import FeatureVector

logger = structlog.get_logger("avv2.main")

_SHUTDOWN_ORDER = ["L5", "L4", "L3", "L2", "L1"]


class AVV2Orchestrator:

    def __init__(self) -> None:
        self._settings = load_settings()
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._layer_status: dict[str, bool] = {
            "L1": False,
            "L2": False,
            "L3": False,
            "L4": False,
            "L5": False,
        }
        self._redis_bus: Optional[RedisStateBus] = None
        self._persistence: Optional[PersistenceStore] = None
        self._audit_logger: Optional[AuditLogger] = None
        self._health_check: Optional[HealthCheck] = None
        self._event_bus: Optional[EventBus] = None
        self._data_ingestor: Optional[DataIngestor] = None
        self._hmm_engine: Optional[HMMEngine] = None
        self._feature_engineer: Optional[FeatureEngineer] = None
        self._regime_decider: Optional[RegimeDecider] = None
        self._intent_generator: Optional[IntentGenerator] = None
        self._rl_optimizer: Optional[RLOptimizer] = None
        self._param_hot_loader: Optional[ParamHotLoader] = None
        self._l4_process: Optional[multiprocessing.Process] = None
        self._l4_watchdog: Optional[L4Watchdog] = None
        self._memory_monitor: Optional[MemoryMonitor] = None
        self._l5_degraded: bool = False
        self._tasks: list[asyncio.Task] = []
        self._live_settings: dict = {}

    def _init_infrastructure(self) -> None:
        redis_cfg = self._settings.redis
        self._redis_bus = RedisStateBus(
            host=redis_cfg.host,
            port=redis_cfg.port,
            db=redis_cfg.db,
            password=redis_cfg.password,
        )

        persist_cfg = self._settings.persistence
        self._persistence = PersistenceStore(
            sqlite_path=persist_cfg.sqlite_path,
            parquet_dir=persist_cfg.parquet_dir,
            audit_log_dir=persist_cfg.audit_log_dir,
            data_retention_days=persist_cfg.data_retention_days,
            audit_retention_days=persist_cfg.audit_retention_days,
        )

        self._audit_logger = AuditLogger(
            module="avv2",
            log_level=self._settings.system.log_level,
            audit_log_dir=persist_cfg.audit_log_dir,
            audit_retention_days=persist_cfg.audit_retention_days,
        )

        self._health_check = HealthCheck()
        self._event_bus = EventBus()

        self._audit_logger.info(
            "infrastructure_initialized",
            details={
                "redis_connected": self._redis_bus.is_connected,
                "persistence_path": persist_cfg.sqlite_path,
            },
        )

    def _init_layers(self) -> None:
        ingest_cfg = self._settings.data_ingestion
        self._data_ingestor = DataIngestor(
            redis_bus=self._redis_bus,
            spot_symbol=ingest_cfg.spot_symbol,
            max_fetch_time_seconds=ingest_cfg.max_fetch_time_seconds,
            retry_delays=ingest_cfg.retry_delays,
        )

        hmm_cfg = self._settings.hmm
        self._hmm_engine = HMMEngine(
            n_components=hmm_cfg.n_components,
            convergence_threshold=hmm_cfg.convergence_tolerance,
            max_iterations=hmm_cfg.max_iterations,
            inference_interval_seconds=hmm_cfg.inference_interval_hours * 3600.0,
        )

        self._feature_engineer = FeatureEngineer(
            kama_period=hmm_cfg.kama_period,
            kama_fast_period=hmm_cfg.kama_fast_period,
            kama_slow_period=hmm_cfg.kama_slow_period,
        )
        self._regime_decider = RegimeDecider(
            confidence_threshold=self._settings.strategy.confidence_threshold,
        )
        self._intent_generator = IntentGenerator(
            panic_threshold=self._settings.strategy.confidence_threshold,
        )

        rl_cfg = self._settings.rl
        self._rl_optimizer = RLOptimizer(
            ppo_learning_rate=rl_cfg.ppo_learning_rate,
            total_timesteps=rl_cfg.total_timesteps,
        )

        self._param_hot_loader = ParamHotLoader(
            config_path=rl_cfg.param_file,
            redis_bus=self._redis_bus,
        )

        self._audit_logger.info("layers_initialized")

    async def _run_l1_loop(self) -> None:
        self._layer_status["L1"] = True
        self._health_check.set_module_status("data_ingestion", "healthy")
        interval = self._settings.data_ingestion.fetch_interval_seconds
        logger.info("L1.started", interval_seconds=interval)
        try:
            while self._running:
                try:
                    point = await self._data_ingestor.fetch_all()
                    if self._redis_bus:
                        self._redis_bus.publish(
                            "hmm:market_data",
                            {
                                "timestamp": point.timestamp,
                                "symbol": point.symbol,
                                "price": point.price,
                                "data_quality": point.data_quality.value,
                            },
                        )
                except Exception as exc:
                    logger.error("L1.fetch_error", error=str(exc))
                    self._health_check.set_module_status("data_ingestion", "degraded")
                await asyncio.sleep(interval)
        finally:
            self._layer_status["L1"] = False
            self._health_check.set_module_status("data_ingestion", "down")
            logger.info("L1.stopped")

    async def _run_l2_loop(self) -> None:
        self._layer_status["L2"] = True
        self._health_check.set_module_status("hmm_engine", "healthy")
        logger.info("L2.started")
        try:
            while self._running:
                try:
                    if self._hmm_engine.should_infer():
                        feature_vector = FeatureVector()
                        prob_matrix, transition_matrix = self._hmm_engine.infer(feature_vector)
                        regime_output = self._regime_decider.decide(
                            prob_matrix=prob_matrix,
                            transition_matrix=transition_matrix,
                            timestamp=time.time(),
                        )
                        if self._persistence:
                            self._persistence.save_hmm_result(asdict(regime_output))
                        if self._redis_bus:
                            self._redis_bus.publish("hmm:regime", asdict(regime_output))
                        self._health_check.set_module_status("hmm_engine", "healthy")
                except Exception as exc:
                    logger.error("L2.inference_error", error=str(exc))
                    self._health_check.set_module_status("hmm_engine", "degraded")
                await asyncio.sleep(self._settings.hmm.inference_interval_hours * 3600.0)
        finally:
            self._layer_status["L2"] = False
            self._health_check.set_module_status("hmm_engine", "down")
            logger.info("L2.stopped")

    async def _run_l3_loop(self) -> None:
        self._layer_status["L3"] = True
        self._health_check.set_module_status("strategy_engine", "healthy")
        logger.info("L3.started")
        try:
            while self._running:
                try:
                    if self._hmm_engine._last_prob_matrix is not None:
                        intent = self._intent_generator.generate(self._hmm_engine._last_prob_matrix)
                        if self._redis_bus:
                            self._redis_bus.publish("strategy:intent", {
                                "regime": intent.regime.value,
                                "intent_name": intent.intent_name,
                                "direction": intent.direction,
                                "confidence": intent.confidence,
                                "panic_zone": intent.panic_zone,
                            })
                        if self._persistence:
                            self._persistence.save_strategy({
                                "strategy_type": intent.intent_name,
                                "execution_mode": "maker",
                                "confidence": intent.confidence,
                                "timestamp": time.time(),
                            })
                except Exception as exc:
                    logger.error("L3.strategy_error", error=str(exc))
                    self._health_check.set_module_status("strategy_engine", "degraded")
                await asyncio.sleep(self._settings.data_ingestion.fetch_interval_seconds)
        finally:
            self._layer_status["L3"] = False
            self._health_check.set_module_status("strategy_engine", "down")
            logger.info("L3.stopped")

    def _start_l4_daemon(self) -> None:
        self._layer_status["L4"] = True
        self._health_check.set_module_status("execution_engine", "healthy")
        logger.info("L4.started_as_daemon")
        try:
            self._l4_process = multiprocessing.Process(
                target=_l4_daemon_entry,
                args=(self._settings,),
                daemon=True,
            )
            self._l4_process.start()
        except Exception as exc:
            logger.error("L4.start_error", error=str(exc))
            self._layer_status["L4"] = False
            self._health_check.set_module_status("execution_engine", "down")

    def _stop_l4_daemon(self) -> None:
        if self._l4_process and self._l4_process.is_alive():
            self._l4_process.terminate()
            self._l4_process.join(timeout=10)
            if self._l4_process.is_alive():
                self._l4_process.kill()
                self._l4_process.join(timeout=5)
        self._layer_status["L4"] = False
        self._health_check.set_module_status("execution_engine", "down")
        logger.info("L4.stopped")

    def _restart_l4_daemon(self) -> None:
        logger.warning("orchestrator.restarting_l4_daemon")
        self._start_l4_daemon()

    async def _l4_watchdog_loop(self) -> None:
        self._l4_watchdog = L4Watchdog(redis_bus=self._redis_bus)
        await self._l4_watchdog.monitor_loop(
            l4_process=self._l4_process,
            restart_fn=self._restart_l4_daemon,
        )

    async def _memory_check_loop(self) -> None:
        while self._running:
            try:
                if self._memory_monitor:
                    status = self._memory_monitor.check()
                    if status.should_degrade and not self._l5_degraded:
                        self._l5_degraded = True
                        logger.warning("orchestrator.stopping_l5_memory_critical", used_gb=status.used_gb)
                    elif not status.should_degrade and self._l5_degraded and status.level.value == "normal":
                        self._l5_degraded = False
                        logger.info("orchestrator.resuming_l5_memory_recovered", used_gb=status.used_gb)
            except Exception as exc:
                logger.error("memory_check_loop.error", error=str(exc))
            await asyncio.sleep(30)

    async def _run_l5_loop(self) -> None:
        self._layer_status["L5"] = True
        self._health_check.set_module_status("rl_engine", "healthy")
        self._param_hot_loader.start()
        rl_cfg = self._settings.rl
        interval_seconds = rl_cfg.optimization_interval_days * 86400
        logger.info("L5.started", interval_days=rl_cfg.optimization_interval_days)
        try:
            while self._running:
                try:
                    if self._l5_degraded:
                        logger.debug("L5.skipped_due_to_memory_degradation")
                        await asyncio.sleep(60)
                        continue
                    current_params = self._param_hot_loader.get_current_params()
                    if current_params:
                        self._rl_optimizer.set_current_params(current_params)
                    sharpe = current_params.get("sharpe_ratio", 1.0) if current_params else 1.0
                    max_dd = current_params.get("max_drawdown", 0.1) if current_params else 0.1
                    win_r = current_params.get("win_rate", 0.55) if current_params else 0.55
                    tail_r = current_params.get("tail_risk_ratio", 0.05) if current_params else 0.05
                    updated = self._rl_optimizer.optimize(
                        sharpe_ratio=sharpe,
                        max_drawdown=max_dd,
                        win_rate=win_r,
                        tail_risk_ratio=tail_r,
                    )
                    if updated and self._redis_bus:
                        self._redis_bus.publish("rl:param_update", updated)
                except Exception as exc:
                    logger.error("L5.optimization_error", error=str(exc))
                    self._health_check.set_module_status("rl_engine", "degraded")
                await asyncio.sleep(min(interval_seconds, 3600))
        finally:
            self._param_hot_loader.stop()
            self._layer_status["L5"] = False
            self._health_check.set_module_status("rl_engine", "down")
            logger.info("L5.stopped")

    async def _shutdown(self) -> None:
        logger.info("shutdown.initiated", order=_SHUTDOWN_ORDER)
        self._running = False

        self._layer_status["L5"] = False
        self._health_check.set_module_status("rl_engine", "down")
        if self._param_hot_loader:
            self._param_hot_loader.stop()
        logger.info("shutdown.L5_complete")

        self._stop_l4_daemon()
        logger.info("shutdown.L4_complete")

        self._layer_status["L3"] = False
        self._health_check.set_module_status("strategy_engine", "down")
        logger.info("shutdown.L3_complete")

        self._layer_status["L2"] = False
        self._health_check.set_module_status("hmm_engine", "down")
        logger.info("shutdown.L2_complete")

        self._layer_status["L1"] = False
        self._health_check.set_module_status("data_ingestion", "down")
        if self._data_ingestor:
            await self._data_ingestor.close()
        logger.info("shutdown.L1_complete")

        for task in self._tasks:
            if not task.done():
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass

        if self._redis_bus:
            self._redis_bus.close()
        if self._persistence:
            self._persistence.close()

        self._audit_logger.info("shutdown.complete")

    def _verify_health(self) -> bool:
        if not self._health_check:
            return False
        status = self._health_check.check()
        status_dict = asdict(status)
        all_healthy = True
        for key in ("data_ingestion", "hmm_engine", "strategy_engine", "execution_engine", "rl_engine"):
            state = status_dict.get(key, "down")
            if state in ("down", "critical"):
                logger.warning("health_check.module_down", module=key, state=state)
                all_healthy = False
            else:
                logger.info("health_check.module_ok", module=key, state=state)
        return all_healthy

    async def _system_subscriber(self) -> None:
        if self._redis_bus is None:
            return
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _on_kill(msg):
            asyncio.run_coroutine_threadsafe(queue.put(("system:kill_switch", msg)), loop)

        def _on_reload(msg):
            asyncio.run_coroutine_threadsafe(queue.put(("system:reload", msg)), loop)

        def _on_config(msg):
            asyncio.run_coroutine_threadsafe(queue.put(("system:config_updated", msg)), loop)

        def _on_memory(msg):
            asyncio.run_coroutine_threadsafe(queue.put(("memory:degrade", msg)), loop)

        self._redis_bus.subscribe("system:kill_switch", _on_kill)
        self._redis_bus.subscribe("system:reload", _on_reload)
        self._redis_bus.subscribe("system:config_updated", _on_config)
        self._redis_bus.subscribe("memory:degrade", _on_memory)

        while self._running:
            try:
                channel, msg = await asyncio.wait_for(queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            await self._handle_system_message(channel, msg)

    async def _handle_system_message(self, channel: str, msg: dict) -> None:
        if channel == "system:kill_switch":
            logger.info("system.kill_switch_received")
            await self._shutdown()
        elif channel == "system:reload":
            logger.info("system.reload_received")
            if self._param_hot_loader:
                self._param_hot_loader.force_reload()
                params = self._param_hot_loader.get_current_params()
                enforced = ParameterMoat().enforce(params)
                if self._rl_optimizer:
                    self._rl_optimizer.set_current_params(enforced)
        elif channel == "system:config_updated":
            logger.info("system.config_updated_received")
            if isinstance(msg, dict):
                self._live_settings.update(msg)
        elif channel == "memory:degrade":
            logger.warning("system.memory_degrade_received")
            if not self._l5_degraded:
                self._l5_degraded = True
                logger.warning("orchestrator.stopping_l5_due_to_memory")
        elif channel == "memory:recover":
            logger.info("system.memory_recover_received")
            if self._l5_degraded:
                self._l5_degraded = False
                logger.info("orchestrator.resuming_l5_after_memory_recovery")

    def _run_startup_check(self) -> bool:
        try:
            sst = StartupSelfTest(
                redis_bus=self._redis_bus,
                secret_store=None,
                dry_run=True,
            )
            result = sst.run_all_checks()
            if not result.all_passed and not result.degraded_mode:
                logger.error("startup_self_test.failed", steps=[s.step_name for s in result.steps if not s.passed])
                return False
            if result.degraded_mode:
                logger.warning("startup_self_test.degraded")
            return True
        except Exception as exc:
            logger.error("startup_self_test.error", error=str(exc))
            return False

    async def run(self) -> None:
        self._init_infrastructure()
        self._init_layers()

        if not self._run_startup_check():
            logger.error("startup_self_test.failed_refusing_run")
            self._audit_logger.error("startup_self_test_failed")
            return

        if sys.platform != "win32":
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, lambda: asyncio.ensure_future(self._shutdown()))

        self._running = True
        self._audit_logger.info("system_starting")

        self._memory_monitor = MemoryMonitor(redis_bus=self._redis_bus)

        self._start_l4_daemon()

        self._tasks = [
            asyncio.create_task(self._run_l1_loop(), name="L1"),
            asyncio.create_task(self._run_l2_loop(), name="L2"),
            asyncio.create_task(self._run_l3_loop(), name="L3"),
            asyncio.create_task(self._run_l5_loop(), name="L5"),
            asyncio.create_task(self._system_subscriber(), name="system_sub"),
            asyncio.create_task(self._l4_watchdog_loop(), name="L4_watchdog"),
            asyncio.create_task(self._memory_check_loop(), name="memory_monitor"),
        ]

        await asyncio.sleep(3)
        healthy = self._verify_health()
        self._audit_logger.info(
            "health_check_completed",
            details={"all_healthy": healthy},
        )

        try:
            await self._shutdown_event.wait()
        except asyncio.CancelledError:
            pass
        finally:
            if self._running:
                await self._shutdown()


async def _l4_process_intent(engine, redis_bus, intent_msg: dict) -> None:
    symbol = intent_msg.get("symbol", "")
    side_str = intent_msg.get("side", "buy")
    quantity = intent_msg.get("quantity", 1.0)
    side = OrderSide.BUY if side_str == "buy" else OrderSide.SELL
    result = await engine.execute_order(symbol, side, quantity)
    redis_bus.publish("execution:status", {
        "order_id": result.order_id,
        "symbol": result.symbol,
        "side": result.side.value,
        "status": result.status,
        "filled_quantity": result.filled_quantity,
        "avg_fill_price": result.avg_fill_price,
        "timestamp": time.time(),
    })


async def _l4_process_regime(engine, doom_mgr, regime_msg: dict) -> None:
    regime = regime_msg.get("regime", "")
    net_delta = engine._position_tracker.net_delta
    if engine._doom_hedge.should_activate(regime=regime, net_delta=net_delta):
        await doom_mgr._attempt_doom_put_purchase(force_attempt=True)


async def _l4_run_theta_gamma_cycle(engine, roll_executor, redis_bus) -> None:
    actions = await engine.run_theta_gamma_check()
    for action in actions:
        if action.get("action") == "force_roll":
            await roll_executor.execute_roll(action)
        elif action.get("action") == "profit_take":
            redis_bus.publish("execution:profit_take", action)


async def _l4_daemon_main(settings) -> None:
    logger_l4 = structlog.get_logger("L4.daemon")
    logger_l4.info("L4.daemon.main_started")

    redis_cfg = settings.redis
    redis_bus = RedisStateBus(
        host=redis_cfg.host,
        port=redis_cfg.port,
        db=redis_cfg.db,
        password=redis_cfg.password,
    )

    try:
        secret_store = EncryptedFileStore()
        creds = secret_store.get_exchange_credentials("okx")
    except Exception:
        creds = {}

    okx_adapter = OKXAdapter(
        api_key=creds.get("api_key", ""),
        secret=creds.get("secret", ""),
        passphrase=creds.get("passphrase", ""),
        sandbox=settings.exchange.sandbox_mode,
        redis_bus=redis_bus,
    )

    margin_checker = MarginPreChecker(exchange_api=okx_adapter)
    mmp_guard = MMPStatusGuard(exchange_api=okx_adapter)

    greeks_provider = GreeksProvider(okx_adapter=okx_adapter)

    flash_crash_detector = FlashCrashDetector(
        threshold_pct=5.0,
        window_seconds=60.0,
        protection_duration_seconds=300.0,
        redis_bus=redis_bus,
    )

    loss_circuit_breaker = LossCircuitBreaker(
        consecutive_days=3,
        reduction_ratio=0.5,
        redis_bus=redis_bus,
    )

    engine = ExecutionEngineV2(
        exchange=okx_adapter,
        redis_bus=redis_bus,
        margin_checker=margin_checker,
        mmp_guard=mmp_guard,
        greeks_provider=greeks_provider,
        flash_crash_detector=flash_crash_detector,
    )
    await engine.start()

    roll_executor = RollExecutor(
        exchange_api=okx_adapter,
        redis_bus=redis_bus,
    )

    doom_hedge_mgr = DoomHedgeManager(
        exchange_api=okx_adapter,
        allocation_rate_min=settings.doom_hedge.allocation_rate_min,
        allocation_rate_max=settings.doom_hedge.allocation_rate_max,
        put_delta_max=settings.doom_hedge.put_delta_max,
        put_min_dte=settings.doom_hedge.put_min_dte,
        failure_alert_days=settings.doom_hedge.failure_alert_days,
        redis_bus=redis_bus,
    )

    synchronizer = OrderStatusSynchronizer(
        position_tracker=engine._position_tracker,
        redis_bus=redis_bus,
    )
    await synchronizer.start()

    intent_queue: asyncio.Queue = asyncio.Queue()
    regime_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def _on_intent(msg):
        asyncio.run_coroutine_threadsafe(intent_queue.put(msg), loop)

    def _on_regime(msg):
        asyncio.run_coroutine_threadsafe(regime_queue.put(msg), loop)

    redis_bus.subscribe("strategy:intent", _on_intent)
    redis_bus.subscribe("hmm:regime", _on_regime)

    theta_gamma_cut = ThetaGammaCut(
        check_interval_seconds=settings.execution.theta_gamma_cut.check_interval_seconds,
    )

    heartbeat_publisher = L4HeartbeatPublisher(redis_bus=redis_bus, interval=30.0)

    check_interval = settings.execution.theta_gamma_cut.check_interval_seconds

    try:
        while True:
            while not intent_queue.empty():
                try:
                    intent = intent_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                try:
                    await _l4_process_intent(engine, redis_bus, intent)
                except Exception as exc:
                    logger_l4.error("L4.intent_process_error", error=str(exc))

            while not regime_queue.empty():
                try:
                    regime_msg = regime_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                try:
                    await _l4_process_regime(engine, doom_hedge_mgr, regime_msg)
                except Exception as exc:
                    logger_l4.error("L4.regime_process_error", error=str(exc))

            try:
                positions = engine._position_tracker.get_positions_list()
                theta_gamma_cut.update_positions(positions)
                actions = theta_gamma_cut.check()
                for action in actions:
                    if action.get("action") == "force_roll":
                        await roll_executor.execute_roll(action)
                    elif action.get("action") == "profit_take":
                        redis_bus.publish("execution:profit_take", action)
            except Exception as exc:
                logger_l4.error("L4.theta_gamma_error", error=str(exc))

            try:
                snapshot = engine._position_tracker.get_snapshot()
                redis_bus.set("execution:positions", snapshot)
            except Exception as exc:
                logger_l4.error("L4.position_snapshot_error", error=str(exc))

            heartbeat_publisher.publish()

            try:
                position_snapshot = engine._position_tracker.get_snapshot()
                positions_data = position_snapshot.get("positions", {})
                for _sym, _pos in positions_data.items():
                    if isinstance(_pos, dict) and _pos.get("current_price"):
                        flash_crash_detector.update_price(_pos["current_price"], time.time())
                        break
            except Exception as exc:
                logger_l4.debug("L4.flash_crash_price_update_skipped", error=str(exc))

            await asyncio.sleep(check_interval)
    except asyncio.CancelledError:
        pass
    finally:
        await synchronizer.stop()
        await engine.stop()
        redis_bus.close()
        logger_l4.info("L4.daemon.main_stopped")


def _l4_daemon_entry(settings) -> None:
    asyncio.run(_l4_daemon_main(settings))


def main() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(20),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    orchestrator = AVV2Orchestrator()
    try:
        asyncio.run(orchestrator.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()