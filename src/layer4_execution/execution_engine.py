import asyncio
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog

from src.infrastructure.config_loader import Settings
from src.infrastructure.event_bus import EventBus
from src.infrastructure.health_check import HealthCheck
from src.infrastructure.audit_logger import AuditLogger
from src.infrastructure.metrics import registry as metrics_registry
from src.layer1_ingestion.okx_adapter import IOKXExchangeAPI
from src.layer4_execution.doom_hedge import DoomHedgeManager
from src.layer4_execution.obi_sniper import OBISniperMode
from src.layer4_execution.pegged_sor import PeggedSOR
from src.layer4_execution.theta_gamma_daemon import ThetaGammaCutDaemon
from src.models.enums import ExecutionMode, OrderSide
from src.models.market_data import OrderBookData
from src.models.position_order import OrderResult, PositionData
from src.models.risk_control import OBIMetrics
from src.models.strategy_execution import ExecutionParams

logger = structlog.get_logger(__name__)

_ORDER_CACHE_DB = "./data/order_cache.db"


class _OrderCache:

    def __init__(self, db_path: str = _ORDER_CACHE_DB) -> None:
        self._db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        conn = sqlite3.connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS cached_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                order_data TEXT NOT NULL,
                retry_count INTEGER DEFAULT 0,
                dispatched INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_cached_dispatched ON cached_orders(dispatched);
            CREATE INDEX IF NOT EXISTS idx_cached_timestamp ON cached_orders(timestamp);
        """)
        conn.commit()
        conn.close()

    def cache_order(self, order_data: dict) -> int:
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "INSERT INTO cached_orders (timestamp, order_data) VALUES (?, ?)",
            (time.time(), json.dumps(order_data, ensure_ascii=False)),
        )
        row_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return row_id

    def fetch_pending_orders(self) -> List[dict]:
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "SELECT id, timestamp, order_data, retry_count FROM cached_orders WHERE dispatched = 0 ORDER BY timestamp ASC"
        )
        rows = cursor.fetchall()
        results = []
        for row in rows:
            results.append({
                "id": row[0],
                "timestamp": row[1],
                "order_data": json.loads(row[2]),
                "retry_count": row[3],
            })
        conn.close()
        return results

    def mark_dispatched(self, record_id: int) -> None:
        conn = sqlite3.connect(self._db_path)
        conn.execute("UPDATE cached_orders SET dispatched = 1 WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()

    def increment_retry(self, record_id: int) -> None:
        conn = sqlite3.connect(self._db_path)
        conn.execute("UPDATE cached_orders SET retry_count = retry_count + 1 WHERE id = ?", (record_id,))
        conn.commit()
        conn.close()

    def recover_pending(self, max_retries: int = 3) -> List[dict]:
        conn = sqlite3.connect(self._db_path)
        cursor = conn.execute(
            "SELECT id, timestamp, order_data, retry_count FROM cached_orders WHERE dispatched = 0 AND retry_count < ? ORDER BY timestamp ASC",
            (max_retries,),
        )
        rows = cursor.fetchall()
        results = []
        for row in rows:
            results.append({
                "id": row[0],
                "timestamp": row[1],
                "order_data": json.loads(row[2]),
                "retry_count": row[3],
            })
        conn.close()
        return results


class ExecutionEngine:

    def __init__(
        self,
        exchange_api: IOKXExchangeAPI,
        event_bus: EventBus,
        health_check: HealthCheck,
        settings: Optional[Settings] = None,
        order_cache_db: str = _ORDER_CACHE_DB,
    ) -> None:
        self._api = exchange_api
        self._event_bus = event_bus
        self._health_check = health_check
        self._settings = settings or Settings()

        exec_cfg = self._settings.execution
        obi_cfg = exec_cfg.obi
        tg_cfg = exec_cfg.theta_gamma_cut
        doom_cfg = self._settings.doom_hedge
        okx_cfg = self._settings.okx

        self._pegged_sor = PeggedSOR(
            exchange_api=exchange_api,
            max_wait_seconds=exec_cfg.pegged_sor.max_wait_seconds,
            step_interval_seconds=exec_cfg.pegged_sor.step_interval_seconds,
            decay_approach_factor=exec_cfg.pegged_sor.decay_approach_factor,
            tick_size=okx_cfg.tick_size,
        )

        self._obi_sniper = OBISniperMode(
            sniper_threshold=obi_cfg.sniper_threshold,
            exit_sniper_threshold=obi_cfg.exit_sniper_threshold,
            maker_only_range=obi_cfg.maker_only_range,
            stale_data_threshold_seconds=obi_cfg.stale_data_threshold_seconds,
            force_maker_delay_seconds=obi_cfg.force_maker_delay_seconds,
            slippage_protection_pct=obi_cfg.slippage_protection_pct,
        )

        self._theta_gamma_daemon = ThetaGammaCutDaemon(
            check_interval_seconds=tg_cfg.check_interval_seconds,
            profit_take_threshold=tg_cfg.profit_take_threshold,
            force_roll_dte=tg_cfg.force_roll_dte,
            roll_retry_interval_minutes=tg_cfg.roll_retry_interval_minutes,
            roll_max_retries=tg_cfg.roll_max_retries,
        )

        self._doom_hedge = DoomHedgeManager(
            exchange_api=exchange_api,
            allocation_rate_min=doom_cfg.allocation_rate_min,
            allocation_rate_max=doom_cfg.allocation_rate_max,
            put_delta_max=doom_cfg.put_delta_max,
            put_min_dte=doom_cfg.put_min_dte,
            failure_alert_days=doom_cfg.failure_alert_days,
        )

        self._order_cache = _OrderCache(order_cache_db)
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        if self._running:
            logger.warning("execution_engine.already_running")
            return
        self._running = True
        self._theta_gamma_daemon.start()
        self._health_check.set_module_status("execution_engine", "healthy")
        logger.info("execution_engine.started")

    async def stop(self) -> None:
        self._running = False
        self._theta_gamma_daemon.stop()
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._health_check.set_module_status("execution_engine", "down")
        logger.info("execution_engine.stopped")

    async def execute_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        execution_params: Optional[ExecutionParams] = None,
    ) -> OrderResult:
        try:
            ob = await self._api.get_orderbook(symbol)
            obi_metrics = self._obi_sniper.update_orderbook(ob)
            execution_mode = self._obi_sniper.get_execution_mode()

            logger.info(
                "execution_engine.execute_order",
                symbol=symbol,
                side=side.value,
                quantity=quantity,
                mode=execution_mode.value,
                obi=round(obi_metrics.obi, 4),
            )

            if execution_mode == ExecutionMode.SNIPER:
                result = await self._execute_sniper(symbol, side, quantity, ob)
            else:
                result = await self._pegged_sor.execute(symbol, side, quantity)

            if result.status == "filled" or result.filled_quantity > 0:
                await self._event_bus.publish_async(
                    "order_filled",
                    payload={
                        "order_id": result.order_id,
                        "symbol": symbol,
                        "side": side.value,
                        "quantity": quantity,
                        "filled_quantity": result.filled_quantity,
                        "avg_fill_price": result.avg_fill_price,
                        "execution_mode": execution_mode.value,
                        "obi": obi_metrics.obi,
                    },
                )

            return result

        except Exception as exc:
            logger.error(
                "execution_engine.execute_order_failed",
                symbol=symbol,
                side=side.value,
                error=str(exc),
            )
            self._order_cache.cache_order({
                "symbol": symbol,
                "side": side.value,
                "quantity": quantity,
                "timestamp": time.time(),
                "error": str(exc),
            })
            self._health_check.set_module_status("execution_engine", "degraded")
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

    async def _execute_sniper(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        ob: OrderBookData,
    ) -> OrderResult:
        expected_price = 0.0
        if side == OrderSide.BUY and ob.asks:
            expected_price = ob.asks[0].price
        elif side == OrderSide.SELL and ob.bids:
            expected_price = ob.bids[0].price

        result = await self._api.submit_market_order(symbol, side, quantity)

        if result.status in ("filled", "partial") and expected_price > 0.0:
            slippage_breached = self._obi_sniper.check_slippage_protection(
                expected_price=expected_price,
                actual_price=result.avg_fill_price,
            )
            if slippage_breached:
                logger.warning(
                    "execution_engine.sniper_slippage_exit",
                    symbol=symbol,
                    expected=expected_price,
                    actual=result.avg_fill_price,
                )

        return result

    async def flush_cached_orders(self) -> Dict[str, Any]:
        pending = self._order_cache.fetch_pending_orders()
        results = {"dispatched": 0, "failed": 0, "total": len(pending)}

        for record in pending:
            order_data = record["order_data"]
            try:
                symbol = order_data["symbol"]
                side = OrderSide(order_data["side"])
                quantity = order_data["quantity"]

                result = await self.execute_order(symbol, side, quantity)
                if result.status in ("filled", "partial"):
                    self._order_cache.mark_dispatched(record["id"])
                    results["dispatched"] += 1
                else:
                    self._order_cache.increment_retry(record["id"])
                    results["failed"] += 1

            except Exception as exc:
                self._order_cache.increment_retry(record["id"])
                results["failed"] += 1
                logger.error(
                    "execution_engine.cache_flush_error",
                    record_id=record["id"],
                    error=str(exc),
                )

        if results["dispatched"] > 0:
            logger.info("execution_engine.cache_flushed", **results)
        return results

    async def update_positions_to_daemon(self, positions: list) -> None:
        self._theta_gamma_daemon.update_positions(positions)

    async def process_doom_hedge_allocation(self, profit_premium: float) -> Dict[str, Any]:
        return await self._doom_hedge.process_profit_allocation(profit_premium)

    async def daily_doom_hedge_retry(self) -> Dict[str, Any]:
        return await self._doom_hedge.daily_retry()

    def get_obi_metrics(self) -> OBIMetrics:
        return OBIMetrics(
            timestamp=time.time(),
            obi=self._obi_sniper.current_obi,
        )

    def get_execution_mode(self) -> ExecutionMode:
        return self._obi_sniper.get_execution_mode()

    def get_daemon_status(self) -> dict:
        return self._theta_gamma_daemon.get_status()

    def get_doom_hedge_status(self) -> dict:
        return {
            "hedge_account_balance": self._doom_hedge.hedge_account_balance,
            "pending_cash": self._doom_hedge.pending_cash,
            "held_puts": self._doom_hedge.held_puts,
            "consecutive_purchase_failures": self._doom_hedge.consecutive_purchase_failures,
        }

    @property
    def is_running(self) -> bool:
        return self._running

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        result = await self._exchange.cancel_order(order_id, symbol)
        self._ensure_audit_logger().info(
            "order_cancelled",
            details={
                "operation_type": "order_cancellation",
                "parameters": {"order_id": order_id, "symbol": symbol},
                "result": {"status": result.status, "order_id": result.order_id},
                "operator": "execution_engine_v2",
            },
        )
        return result

    async def execute_roll(self, action: dict):
        from src.layer4_execution.roll_executor import RollExecutor
        roll_executor = RollExecutor(
            exchange_api=self._exchange,
            redis_bus=self._redis_bus,
        )
        result = await roll_executor.execute_roll(action)
        self._ensure_audit_logger().info(
            "roll_executed",
            details={
                "operation_type": "roll",
                "parameters": action,
                "result": {"success": result.success, "retry_scheduled": result.retry_scheduled},
                "operator": "execution_engine_v2",
            },
        )
        return result

    @property
    def pegged_sor(self) -> PeggedSOR:
        return self._pegged_sor

    @property
    def obi_sniper(self) -> OBISniperMode:
        return self._obi_sniper

    @property
    def theta_gamma_daemon(self) -> ThetaGammaCutDaemon:
        return self._theta_gamma_daemon

    @property
    def doom_hedge(self) -> DoomHedgeManager:
        return self._doom_hedge


class ExecutionEngineV2:

    def __init__(
        self,
        exchange=None,
        redis_bus=None,
        dry_run: bool = False,
        max_portfolio_delta: float = 0.30,
        max_portfolio_vega: float = 1000.0,
        margin_checker=None,
        mmp_guard=None,
        greeks_provider=None,
        flash_crash_detector=None,
    ) -> None:
        self._exchange = exchange
        self._redis_bus = redis_bus
        self._dry_run = dry_run
        self._running = False
        self._margin_checker = margin_checker
        self._mmp_guard = mmp_guard
        self._greeks_provider = greeks_provider
        self._flash_crash_detector = flash_crash_detector
        self._safe_mode = False

        from src.layer4_execution.position_tracker import PositionTracker
        self._position_tracker = PositionTracker(
            max_portfolio_delta=max_portfolio_delta,
            max_portfolio_vega=max_portfolio_vega,
        )

        from src.layer4_execution.theta_gamma_cut import ThetaGammaCut
        self._theta_gamma_cut = ThetaGammaCut()

        from src.layer4_execution.doom_hedge import DoomHedge
        self._doom_hedge = DoomHedge()

        from src.layer4_execution.obi_sniper import OBISniperMode
        self._obi_sniper = OBISniperMode()

        from src.layer4_execution.pegged_sor import PeggedSOR
        self._pegged_sor = PeggedSOR(exchange=exchange)

        self._audit_logger: Optional[AuditLogger] = None

    def _ensure_audit_logger(self) -> AuditLogger:
        if self._audit_logger is None:
            self._audit_logger = AuditLogger(module="execution_engine_v2")
        return self._audit_logger

    async def start(self) -> None:
        self._running = True
        logger.info("execution_engine_v2.started", dry_run=self._dry_run)

    async def stop(self) -> None:
        self._running = False
        logger.info("execution_engine_v2.stopped")

    async def execute_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        execution_params=None,
    ) -> OrderResult:
        _t_start = time.time()
        if not self._running:
            metrics_registry.inc_counter("avv_risk_trigger_total", labels={"check": "not_running"})
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

        if self._safe_mode:
            existing_pos = self._position_tracker._positions.get(symbol)
            if existing_pos is None:
                logger.warning("execution_engine_v2.safe_mode_reject", symbol=symbol)
                metrics_registry.inc_counter("avv_risk_trigger_total", labels={"check": "safe_mode"})
                return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

        if self._flash_crash_detector is not None and not self._flash_crash_detector.can_open_new_position():
            is_close = False
            existing_pos = self._position_tracker._positions.get(symbol)
            if existing_pos is not None:
                if (side == OrderSide.SELL and existing_pos.quantity > 0) or (side == OrderSide.BUY and existing_pos.quantity < 0):
                    is_close = True
            if not is_close and not self._flash_crash_detector.can_doom_hedge():
                logger.warning("execution_engine_v2.flash_crash_reject", symbol=symbol, side=side.value)
                metrics_registry.inc_counter("avv_risk_trigger_total", labels={"check": "flash_crash"})
                return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

        try:
            if self._margin_checker is not None:
                estimated_margin = execution_params.estimated_margin if execution_params and hasattr(execution_params, 'estimated_margin') else 0.0
                margin_result = await self._margin_checker.check_before_order(estimated_margin)
                if not margin_result.passed:
                    metrics_registry.inc_counter("avv_risk_trigger_total", labels={"check": "margin"})
                    logger.warning(
                        "execution_engine_v2.margin_rejected",
                        symbol=symbol,
                        estimated_post_ratio=margin_result.estimated_post_ratio,
                        max_ratio=margin_result.max_margin_ratio,
                    )
                    metrics_registry.observe_histogram("avv_order_latency_seconds", time.time() - _t_start)
                    return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

            if self._mmp_guard is not None:
                mmp_result = await self._mmp_guard.ensure_unfrozen_or_reset()
                if mmp_result.reset_attempted and mmp_result.reset_succeeded:
                    self._ensure_audit_logger().info(
                        "mmp_reset",
                        details={
                            "operation_type": "mmp_reset",
                            "parameters": {"symbol": symbol},
                            "result": "reset_succeeded",
                            "operator": "execution_engine_v2",
                        },
                    )
                if mmp_result.frozen and not mmp_result.reset_succeeded:
                    metrics_registry.inc_counter("avv_risk_trigger_total", labels={"check": "mmp"})
                    logger.warning(
                        "execution_engine_v2.mmp_frozen",
                        symbol=symbol,
                        reset_attempted=mmp_result.reset_attempted,
                    )
                    metrics_registry.observe_histogram("avv_order_latency_seconds", time.time() - _t_start)
                    return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

            ob = await self._exchange.get_orderbook(symbol)
            obi_metrics = self._obi_sniper.update_orderbook(ob)
            execution_mode = self._obi_sniper.get_execution_mode()

            logger.info(
                "execution_engine_v2.execute_order",
                symbol=symbol,
                side=side.value,
                quantity=quantity,
                mode=execution_mode.value,
                obi=round(obi_metrics.obi, 4),
            )

            if execution_mode == ExecutionMode.SNIPER:
                result = await self._exchange.submit_market_order(symbol, side, quantity)
            else:
                ob2 = await self._exchange.get_orderbook(symbol)
                if ob2.bids and ob2.asks:
                    peg_price = self._pegged_sor._compute_peg_price(ob2, side)
                    result = await self._exchange.submit_limit_order(symbol, side, quantity, peg_price)
                else:
                    result = await self._exchange.submit_market_order(symbol, side, quantity)

            if result.status == "filled" and result.filled_quantity > 0:
                greeks_data = None
                if self._greeks_provider is not None:
                    greeks_data = await self._greeks_provider.get_greeks(symbol, result.avg_fill_price)

                delta = greeks_data.delta if greeks_data and greeks_data.is_valid else 0.0
                gamma = greeks_data.gamma if greeks_data and greeks_data.is_valid else 0.0
                theta = greeks_data.theta if greeks_data and greeks_data.is_valid else 0.0
                vega = greeks_data.vega if greeks_data and greeks_data.is_valid else 0.0
                dte = greeks_data.dte if greeks_data and greeks_data.is_valid else 30.0

                if greeks_data is not None and not greeks_data.is_valid:
                    self._safe_mode = True
                    if self._redis_bus:
                        self._redis_bus.publish("system:alert", {
                            "level": "CRITICAL",
                            "message": "Greeks数据无效，进入安全模式",
                            "symbol": symbol,
                            "timestamp": time.time(),
                        })

                pos = PositionData(
                    symbol=symbol,
                    side=side,
                    quantity=result.filled_quantity,
                    entry_price=result.avg_fill_price,
                    current_price=result.avg_fill_price,
                    delta=delta,
                    gamma=gamma,
                    theta=theta,
                    vega=vega,
                    dte=dte,
                )
                self._position_tracker.on_fill(pos)

                if result.avg_fill_price > 0 and ob.asks:
                    expected_price = ob.asks[0].price if side == OrderSide.BUY else (ob.bids[0].price if ob.bids else 0.0)
                    if expected_price > 0:
                        slippage_bps = abs(result.avg_fill_price - expected_price) / expected_price * 10000
                        metrics_registry.set_gauge("avv_fill_slippage_bps", slippage_bps)

                self._ensure_audit_logger().info(
                    "order_placed",
                    details={
                        "operation_type": "order_placement",
                        "parameters": {"symbol": symbol, "side": side.value, "quantity": quantity, "mode": execution_mode.value},
                        "result": {"order_id": result.order_id, "status": result.status, "filled_quantity": result.filled_quantity, "avg_fill_price": result.avg_fill_price},
                        "operator": "execution_engine_v2",
                    },
                )

                if self._redis_bus:
                    self._redis_bus.publish("execution:status", {
                        "order_id": result.order_id,
                        "symbol": symbol,
                        "side": side.value,
                        "quantity": quantity,
                        "filled_quantity": result.filled_quantity,
                        "avg_fill_price": result.avg_fill_price,
                        "execution_mode": execution_mode.value,
                        "obi": obi_metrics.obi,
                        "timestamp": time.time(),
                    })

            metrics_registry.observe_histogram("avv_order_latency_seconds", time.time() - _t_start)
            return result

        except Exception as exc:
            logger.error(
                "execution_engine_v2.execute_order_failed",
                symbol=symbol,
                side=side.value,
                error=str(exc),
            )
            metrics_registry.observe_histogram("avv_order_latency_seconds", time.time() - _t_start)
            return OrderResult(symbol=symbol, side=side, status="rejected", timestamp=time.time())

    async def run_theta_gamma_check(self) -> list:
        positions = self._position_tracker.get_positions_list()
        self._theta_gamma_cut.update_positions(positions)
        return self._theta_gamma_cut.check()

    async def run_doom_hedge_check(self, regime: str) -> bool:
        net_delta = self._position_tracker.net_delta
        return self._doom_hedge.should_activate(regime=regime, net_delta=net_delta)

    def get_position_snapshot(self) -> dict:
        return self._position_tracker.get_snapshot()

    def get_obi_metrics(self) -> OBIMetrics:
        return OBIMetrics(
            timestamp=time.time(),
            obi=self._obi_sniper.current_obi,
        )

    def get_execution_mode(self) -> ExecutionMode:
        return self._obi_sniper.get_execution_mode()

    @property
    def position_tracker(self):
        return self._position_tracker

    @property
    def theta_gamma_cut(self):
        return self._theta_gamma_cut

    @property
    def doom_hedge_v2(self):
        return self._doom_hedge

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def safe_mode(self) -> bool:
        return self._safe_mode

    def reset_safe_mode(self) -> None:
        self._safe_mode = False

    async def cancel_order(self, order_id: str, symbol: str) -> OrderResult:
        result = await self._exchange.cancel_order(order_id, symbol)
        self._ensure_audit_logger().info(
            "order_cancelled",
            details={
                "operation_type": "order_cancellation",
                "parameters": {"order_id": order_id, "symbol": symbol},
                "result": {"status": result.status, "order_id": result.order_id},
                "operator": "execution_engine_v2",
            },
        )
        return result

    async def execute_roll(self, action: dict):
        from src.layer4_execution.roll_executor import RollExecutor
        roll_executor = RollExecutor(
            exchange_api=self._exchange,
            redis_bus=self._redis_bus,
        )
        result = await roll_executor.execute_roll(action)
        self._ensure_audit_logger().info(
            "roll_executed",
            details={
                "operation_type": "roll",
                "parameters": action,
                "result": {"success": result.success, "retry_scheduled": result.retry_scheduled},
                "operator": "execution_engine_v2",
            },
        )
        return result