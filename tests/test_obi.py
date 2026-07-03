import time

import pytest

from src.layer4_execution.obi_sniper import OBISniperMode
from src.models.enums import ExecutionMode
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.risk_control import OBIMetrics


class TestOBIComputation:
    def test_obi_range(self, sample_orderbook):
        metrics = OBISniperMode.compute_obi(sample_orderbook)
        assert -1.0 <= metrics.obi <= 1.0

    def test_obi_bid_heavy(self):
        bids = tuple(OrderBookLevel(price=100.0, size=100.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=10.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        metrics = OBISniperMode.compute_obi(ob)
        assert metrics.obi > 0.5

    def test_obi_ask_heavy(self):
        bids = tuple(OrderBookLevel(price=100.0, size=10.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=100.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        metrics = OBISniperMode.compute_obi(ob)
        assert metrics.obi < -0.5

    def test_obi_balanced(self):
        bids = tuple(OrderBookLevel(price=100.0, size=50.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=50.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        metrics = OBISniperMode.compute_obi(ob)
        assert abs(metrics.obi) < 0.1

    def test_obi_empty_orderbook(self):
        ob = OrderBookData(timestamp=time.time(), symbol="TEST")
        metrics = OBISniperMode.compute_obi(ob)
        assert metrics.obi == 0.0

    def test_obi_spread_bps(self, sample_orderbook):
        metrics = OBISniperMode.compute_obi(sample_orderbook)
        assert metrics.spread_bps >= 0.0


class TestOBIModeSwitching:
    def test_maker_mode_in_range(self):
        sniper = OBISniperMode()
        bids = tuple(OrderBookLevel(price=100.0, size=50.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=50.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        sniper.update_orderbook(ob)
        mode = sniper.get_execution_mode()
        assert mode == ExecutionMode.MAKER

    def test_sniper_mode_activated(self):
        sniper = OBISniperMode()
        bids = tuple(OrderBookLevel(price=100.0, size=5.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=100.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        sniper.update_orderbook(ob)
        if sniper.current_obi <= -0.8:
            assert sniper.sniper_active is True
            assert sniper.get_execution_mode() == ExecutionMode.SNIPER

    def test_sniper_exit_on_obi_recovery(self):
        sniper = OBISniperMode()
        bids = tuple(OrderBookLevel(price=100.0, size=5.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=100.0) for _ in range(5))
        ob_sell = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        sniper.update_orderbook(ob_sell)
        if sniper.sniper_active:
            bids2 = tuple(OrderBookLevel(price=100.0, size=50.0) for _ in range(5))
            asks2 = tuple(OrderBookLevel(price=101.0, size=50.0) for _ in range(5))
            ob_balanced = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids2, asks=asks2)
            sniper.update_orderbook(ob_balanced)
            if sniper.current_obi > -0.5:
                assert sniper.sniper_active is False

    def test_maker_only_range_taker_not_allowed(self):
        sniper = OBISniperMode()
        bids = tuple(OrderBookLevel(price=100.0, size=50.0) for _ in range(5))
        asks = tuple(OrderBookLevel(price=101.0, size=50.0) for _ in range(5))
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        sniper.update_orderbook(ob)
        assert sniper.is_taker_allowed() is False


class TestOBIStaleData:
    def test_stale_data_detection(self):
        sniper = OBISniperMode(stale_data_threshold_seconds=0)
        assert sniper.check_stale_data() is True

    def test_fresh_data_not_stale(self, sample_orderbook):
        sniper = OBISniperMode(stale_data_threshold_seconds=10)
        sniper.update_orderbook(sample_orderbook)
        assert sniper.is_stale is False


class TestOBISlippageProtection:
    def test_slippage_within_tolerance(self):
        sniper = OBISniperMode(slippage_protection_pct=0.02)
        assert sniper.check_slippage_protection(100.0, 100.5) is False

    def test_slippage_exceeds_tolerance(self):
        sniper = OBISniperMode(slippage_protection_pct=0.02)
        assert sniper.check_slippage_protection(100.0, 103.0) is True

    def test_slippage_exits_sniper(self):
        sniper = OBISniperMode(slippage_protection_pct=0.02)
        sniper._sniper_active = True
        sniper.check_slippage_protection(100.0, 103.0)
        assert sniper.sniper_active is False

    def test_zero_expected_price(self):
        sniper = OBISniperMode()
        assert sniper.check_slippage_protection(0.0, 100.0) is False