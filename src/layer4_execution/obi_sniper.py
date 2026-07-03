import time
from typing import Optional, Tuple

import numpy as np
import structlog

from src.models.enums import ExecutionMode
from src.models.market_data import OrderBookData
from src.models.risk_control import OBIMetrics

logger = structlog.get_logger(__name__)


class OBISniperMode:

    def __init__(
        self,
        sniper_threshold: float = -0.8,
        exit_sniper_threshold: float = -0.5,
        maker_only_range: Tuple[float, float] = (-0.3, 0.3),
        stale_data_threshold_seconds: int = 2,
        force_maker_delay_seconds: int = 30,
        slippage_protection_pct: float = 0.02,
    ) -> None:
        self._sniper_threshold = sniper_threshold
        self._exit_sniper_threshold = exit_sniper_threshold
        self._maker_only_range = maker_only_range
        self._stale_data_threshold_seconds = stale_data_threshold_seconds
        self._force_maker_delay_seconds = force_maker_delay_seconds
        self._slippage_protection_pct = slippage_protection_pct
        self._sniper_active = False
        self._last_ob_timestamp: float = 0.0
        self._current_obi: float = 0.0
        self._last_obi_timestamp: float = 0.0
        self._stale_mode = False
        self._consecutive_purchase_failures: int = 0

    @staticmethod
    def compute_obi(ob: OrderBookData) -> OBIMetrics:
        if not ob.bids or not ob.asks:
            return OBIMetrics(
                timestamp=ob.timestamp,
                symbol=ob.symbol,
                obi=0.0,
                bid_volume=0.0,
                ask_volume=0.0,
            )

        bid_prices = np.array([level.price for level in ob.bids], dtype=np.float64)
        bid_sizes = np.array([level.size for level in ob.bids], dtype=np.float64)
        ask_prices = np.array([level.price for level in ob.asks], dtype=np.float64)
        ask_sizes = np.array([level.size for level in ob.asks], dtype=np.float64)

        v_bid = float(np.sum(bid_sizes))
        v_ask = float(np.sum(ask_sizes))
        total = v_bid + v_ask
        obi = (v_bid - v_ask) / total if total > 0.0 else 0.0

        best_bid = bid_prices[0] if len(bid_prices) > 0 else 0.0
        best_ask = ask_prices[0] if len(ask_prices) > 0 else 0.0
        spread_bps = 0.0
        if best_bid > 0.0 and best_ask > 0.0:
            mid = (best_bid + best_ask) / 2.0
            if mid > 0.0:
                spread_bps = ((best_ask - best_bid) / mid) * 10000.0

        depth_imbalance = 0.0
        if len(bid_sizes) > 1 and len(ask_sizes) > 1:
            bid_depth = float(np.sum(bid_sizes[:5])) if len(bid_sizes) >= 5 else float(np.sum(bid_sizes))
            ask_depth = float(np.sum(ask_sizes[:5])) if len(ask_sizes) >= 5 else float(np.sum(ask_sizes))
            depth_total = bid_depth + ask_depth
            if depth_total > 0.0:
                depth_imbalance = (bid_depth - ask_depth) / depth_total

        return OBIMetrics(
            timestamp=ob.timestamp,
            symbol=ob.symbol,
            obi=obi,
            bid_volume=v_bid,
            ask_volume=v_ask,
            spread_bps=spread_bps,
            depth_imbalance=depth_imbalance,
        )

    def update_orderbook(self, ob: OrderBookData) -> OBIMetrics:
        now = time.time()
        self._last_ob_timestamp = now

        metrics = self.compute_obi(ob)
        self._current_obi = metrics.obi
        self._last_obi_timestamp = now
        self._stale_mode = False

        self._update_sniper_state()
        logger.debug(
            "obi_sniper.updated",
            obi=round(self._current_obi, 4),
            sniper_active=self._sniper_active,
            stale=self._stale_mode,
        )
        return metrics

    def check_stale_data(self) -> bool:
        now = time.time()
        elapsed = now - self._last_ob_timestamp

        if self._last_ob_timestamp <= 0.0:
            self._stale_mode = True
            return True

        if elapsed > self._force_maker_delay_seconds:
            if self._sniper_active:
                self._sniper_active = False
                logger.warning(
                    "obi_sniper.force_exit_sniper_stale",
                    stale_seconds=round(elapsed, 1),
                )
            self._stale_mode = True
            return True

        if elapsed > self._stale_data_threshold_seconds:
            self._stale_mode = True
            logger.debug("obi_sniper.stale_data", stale_seconds=round(elapsed, 1))
            return True

        self._stale_mode = False
        return False

    def _update_sniper_state(self) -> None:
        obi = self._current_obi

        if self._sniper_active:
            if obi > self._exit_sniper_threshold:
                self._sniper_active = False
                logger.info("obi_sniper.exit_sniper_mode", obi=round(obi, 4))
        else:
            if obi <= self._sniper_threshold:
                self._sniper_active = True
                logger.warning("obi_sniper.enter_sniper_mode", obi=round(obi, 4))

    def get_execution_mode(self) -> ExecutionMode:
        self.check_stale_data()

        if self._stale_mode:
            return ExecutionMode.MAKER

        if self._sniper_active:
            return ExecutionMode.SNIPER

        return ExecutionMode.MAKER

    def is_taker_allowed(self) -> bool:
        if self._stale_mode:
            return False

        if self._sniper_active:
            return True

        obi = self._current_obi
        lo, hi = self._maker_only_range
        if lo <= obi <= hi:
            return False

        return False

    def check_slippage_protection(
        self,
        expected_price: float,
        actual_price: float,
    ) -> bool:
        if expected_price <= 0.0:
            return False
        deviation = abs(actual_price - expected_price) / expected_price
        if deviation > self._slippage_protection_pct:
            self._sniper_active = False
            logger.error(
                "obi_sniper.slippage_breach_exit",
                expected_price=expected_price,
                actual_price=actual_price,
                deviation_pct=round(deviation * 100, 4),
                threshold_pct=round(self._slippage_protection_pct * 100, 2),
            )
            return True
        return False

    @property
    def sniper_active(self) -> bool:
        return self._sniper_active

    @property
    def current_obi(self) -> float:
        return self._current_obi

    @property
    def is_stale(self) -> bool:
        return self._stale_mode