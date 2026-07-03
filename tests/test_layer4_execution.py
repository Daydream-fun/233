from __future__ import annotations

import asyncio
import time
from dataclasses import asdict
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.enums import ExecutionMode, OrderSide
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult, PositionData
from src.models.risk_control import OBIMetrics


def _make_ob(
    symbol: str = "BTC-USD-250115-65000-C",
    best_bid: float = 64900.0,
    best_ask: float = 65100.0,
    bid_size: float = 10.0,
    ask_size: float = 5.0,
) -> OrderBookData:
    return OrderBookData(
        timestamp=time.time(),
        symbol=symbol,
        bids=(OrderBookLevel(price=best_bid, size=bid_size),),
        asks=(OrderBookLevel(price=best_ask, size=ask_size),),
    )


class TestDryRunExchange:
    def test_limit_order_fills_on_price_match(self):
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        ex.set_orderbook("BTC-USD", ob)

        result = asyncio.run(
            ex.submit_limit_order("BTC-USD", OrderSide.BUY, 1.0, 65100.0)
        )
        assert result.status == "filled"
        assert result.filled_quantity == 1.0

    def test_limit_order_pending_if_price_unreachable(self):
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        result = asyncio.run(
            ex.submit_limit_order("BTC-USD", OrderSide.BUY, 1.0, 60000.0)
        )
        assert result.status == "pending"

    def test_market_order_fills_immediately(self):
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        result = asyncio.run(
            ex.submit_market_order("BTC-USD", OrderSide.BUY, 1.0)
        )
        assert result.status == "filled"

    def test_cancel_pending_order(self):
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        result = asyncio.run(
            ex.submit_limit_order("BTC-USD", OrderSide.BUY, 1.0, 60000.0)
        )
        assert result.status == "pending"
        cancel = asyncio.run(
            ex.cancel_order(result.order_id, "BTC-USD")
        )
        assert cancel.status == "cancelled"

    def test_amend_order_price(self):
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        ex.set_orderbook("BTC-USD", ob)
        result = asyncio.run(
            ex.submit_limit_order("BTC-USD", OrderSide.BUY, 1.0, 60000.0)
        )
        assert result.status == "pending"
        amend = asyncio.run(
            ex.amend_order(result.order_id, "BTC-USD", new_price=65100.0)
        )
        assert amend.status == "filled"


class TestPositionTracker:
    def test_add_position_updates_greeks(self):
        from src.layer4_execution.position_tracker import PositionTracker

        tracker = PositionTracker()
        pos = PositionData(
            symbol="BTC-USD-250115-65000-C",
            side=OrderSide.BUY,
            quantity=1.0,
            entry_price=5.0,
            current_price=6.0,
            delta=0.15,
            gamma=0.002,
            vega=50.0,
            dte=15.0,
        )
        tracker.on_fill(pos)
        snapshot = tracker.get_snapshot()
        assert abs(snapshot["net_delta"] - 0.15) < 1e-6
        assert abs(snapshot["net_vega"] - 50.0) < 1e-6

    def test_remove_position(self):
        from src.layer4_execution.position_tracker import PositionTracker

        tracker = PositionTracker()
        pos = PositionData(
            symbol="BTC-USD-250115-65000-C",
            side=OrderSide.BUY,
            quantity=1.0,
            entry_price=5.0,
            current_price=6.0,
            delta=0.15,
            gamma=0.002,
            vega=50.0,
            dte=15.0,
        )
        tracker.on_fill(pos)
        tracker.remove_position("BTC-USD-250115-65000-C")
        snapshot = tracker.get_snapshot()
        assert abs(snapshot["net_delta"]) < 1e-6

    def test_portfolio_delta_exceeds_limit(self):
        from src.layer4_execution.position_tracker import PositionTracker

        tracker = PositionTracker(max_portfolio_delta=0.30)
        pos = PositionData(
            symbol="BTC-USD-250115-65000-C",
            side=OrderSide.BUY,
            quantity=3.0,
            entry_price=5.0,
            current_price=6.0,
            delta=0.15,
            gamma=0.002,
            vega=50.0,
            dte=15.0,
        )
        tracker.on_fill(pos)
        assert tracker.is_delta_limit_breached()


class TestPeggedSORTimeDecay:
    def test_peg_price_adjusts_after_3_cycles(self):
        from src.layer4_execution.pegged_sor import PeggedSOR
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        sor = PeggedSOR(
            exchange=ex,
            max_wait_seconds=15,
            step_interval_seconds=1,
            decay_approach_factor=0.5,
            tick_size=0.5,
        )
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        ex.set_orderbook("BTC-USD", ob)

        prices = []
        for i in range(4):
            elapsed = (i + 1) * 1.0
            decay = min(elapsed / sor._max_wait_seconds, 1.0)
            peg = sor._compute_peg_price(ob, OrderSide.BUY)
            adjusted = sor._compute_adjusted_price(peg, ob, OrderSide.BUY, decay, sor._decay_approach_factor)
            prices.append(adjusted)

        assert len(prices) == 4
        assert prices[0] < prices[1] < prices[2] < prices[3]

    def test_peg_price_buy_side_starts_at_best_bid_plus_tick(self):
        from src.layer4_execution.pegged_sor import PeggedSOR
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        sor = PeggedSOR(exchange=ex, tick_size=0.5)
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        peg = sor._compute_peg_price(ob, OrderSide.BUY)
        assert peg == 64900.5

    def test_peg_price_sell_side_starts_at_best_ask_minus_tick(self):
        from src.layer4_execution.pegged_sor import PeggedSOR
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        sor = PeggedSOR(exchange=ex, tick_size=0.5)
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        peg = sor._compute_peg_price(ob, OrderSide.SELL)
        assert peg == 65099.5


class TestOBISniper:
    def test_sniper_mode_activated_on_extreme_obi(self):
        from src.layer4_execution.obi_sniper import OBISniperMode

        sniper = OBISniperMode(sniper_threshold=-0.8)
        ob = OrderBookData(
            timestamp=time.time(),
            symbol="BTC-USD",
            bids=tuple(OrderBookLevel(price=65000.0 + i, size=100.0) for i in range(5)),
            asks=tuple(OrderBookLevel(price=65100.0 + i, size=5.0) for i in range(5)),
        )
        metrics = sniper.update_orderbook(ob)
        assert metrics.obi > 0.5
        mode = sniper.get_execution_mode()
        assert mode == ExecutionMode.MAKER

    def test_sniper_mode_triggers_on_negative_obi(self):
        from src.layer4_execution.obi_sniper import OBISniperMode

        sniper = OBISniperMode(sniper_threshold=-0.8)
        ob = OrderBookData(
            timestamp=time.time(),
            symbol="BTC-USD",
            bids=tuple(OrderBookLevel(price=65000.0 + i, size=5.0) for i in range(5)),
            asks=tuple(OrderBookLevel(price=65100.0 + i, size=100.0) for i in range(5)),
        )
        metrics = sniper.update_orderbook(ob)
        assert metrics.obi < -0.5
        mode = sniper.get_execution_mode()
        assert mode == ExecutionMode.SNIPER


class TestThetaGammaCut:
    def test_profit_take_triggers_liquidation(self):
        from src.layer4_execution.theta_gamma_cut import ThetaGammaCut

        cut = ThetaGammaCut(
            check_interval_seconds=1,
            profit_take_threshold=0.50,
            force_roll_dte=21,
        )
        positions = [
            PositionData(
                symbol="BTC-USD-250115-65000-C",
                side=OrderSide.BUY,
                quantity=1.0,
                entry_price=2.0,
                current_price=5.0,
                unrealized_pnl=3.0,
                delta=0.15,
                gamma=0.002,
                vega=50.0,
                dte=30.0,
            )
        ]
        cut.update_positions(positions)
        actions = cut.check()
        assert any(a["action"] == "profit_take" for a in actions)

    def test_force_roll_on_low_dte(self):
        from src.layer4_execution.theta_gamma_cut import ThetaGammaCut

        cut = ThetaGammaCut(
            check_interval_seconds=1,
            profit_take_threshold=0.50,
            force_roll_dte=21,
        )
        positions = [
            PositionData(
                symbol="BTC-USD-250115-65000-C",
                side=OrderSide.BUY,
                quantity=1.0,
                entry_price=5.0,
                current_price=5.0,
                unrealized_pnl=0.0,
                delta=0.15,
                gamma=0.002,
                vega=50.0,
                dte=10.0,
            )
        ]
        cut.update_positions(positions)
        actions = cut.check()
        assert any(a["action"] == "force_roll" for a in actions)

    def test_no_action_when_positions_healthy(self):
        from src.layer4_execution.theta_gamma_cut import ThetaGammaCut

        cut = ThetaGammaCut(
            check_interval_seconds=1,
            profit_take_threshold=0.50,
            force_roll_dte=21,
        )
        positions = [
            PositionData(
                symbol="BTC-USD-250115-65000-C",
                side=OrderSide.BUY,
                quantity=1.0,
                entry_price=5.0,
                current_price=5.5,
                unrealized_pnl=0.5,
                delta=0.15,
                gamma=0.002,
                vega=50.0,
                dte=30.0,
            )
        ]
        cut.update_positions(positions)
        actions = cut.check()
        assert len(actions) == 0


class TestDoomHedge:
    def test_doom_hedge_triggers_on_panic_and_high_delta(self):
        from src.layer4_execution.doom_hedge import DoomHedge

        hedge = DoomHedge(
            put_delta_max=0.02,
            put_min_dte=180,
        )
        should_hedge = hedge.should_activate(
            regime="panic",
            net_delta=0.25,
            max_portfolio_delta=0.30,
        )
        assert should_hedge is True

    def test_doom_hedge_no_action_in_bull_trend(self):
        from src.layer4_execution.doom_hedge import DoomHedge

        hedge = DoomHedge(
            put_delta_max=0.02,
            put_min_dte=180,
        )
        should_hedge = hedge.should_activate(
            regime="bull_trend",
            net_delta=0.15,
            max_portfolio_delta=0.30,
        )
        assert should_hedge is False


class TestExecutionEngineIntegration:
    def test_dry_run_full_flow(self):
        from src.layer4_execution.execution_engine import ExecutionEngineV2
        from src.layer4_execution.exchange_base import DryRunExchange

        ex = DryRunExchange()
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        ex.set_orderbook("BTC-USD", ob)

        engine = ExecutionEngineV2(exchange=ex, dry_run=True)
        asyncio.run(engine.start())
        result = asyncio.run(
            engine.execute_order("BTC-USD", OrderSide.BUY, 1.0)
        )
        assert result.status in ("filled", "pending", "cancelled")

    def test_theta_gamma_cut_intercepts_order(self):
        from src.layer4_execution.execution_engine import ExecutionEngineV2
        from src.layer4_execution.exchange_base import DryRunExchange
        from src.layer4_execution.theta_gamma_cut import ThetaGammaCut

        ex = DryRunExchange()
        ob = _make_ob(best_bid=64900.0, best_ask=65100.0)
        ex.set_orderbook("BTC-USD", ob)

        engine = ExecutionEngineV2(exchange=ex, dry_run=True)

        positions = [
            PositionData(
                symbol="BTC-USD-250115-65000-C",
                side=OrderSide.BUY,
                quantity=1.0,
                entry_price=2.0,
                current_price=5.0,
                unrealized_pnl=3.0,
                delta=0.15,
                gamma=0.002,
                vega=50.0,
                dte=30.0,
            )
        ]
        engine._theta_gamma_cut.update_positions(positions)
        actions = engine._theta_gamma_cut.check()
        assert any(a["action"] == "profit_take" for a in actions)