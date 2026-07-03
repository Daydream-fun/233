from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer4_execution.doom_hedge import DoomHedge, DoomHedgeManager
from src.models.enums import OrderSide
from src.models.market_data import OptionChainData, OptionQuote
from src.models.position_order import OrderResult


class TestDoomHedgeShouldActivate:

    def test_panic_high_delta_activates(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="panic", net_delta=-0.28, max_portfolio_delta=0.30) is True

    def test_panic_high_delta_positive(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="panic", net_delta=0.25, max_portfolio_delta=0.30) is True

    def test_panic_low_delta_no_activate(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="panic", net_delta=-0.20, max_portfolio_delta=0.30) is False

    def test_non_panic_no_activate(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="chop", net_delta=-0.28, max_portfolio_delta=0.30) is False

    def test_bull_trend_no_activate(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="bull_trend", net_delta=-0.28, max_portfolio_delta=0.30) is False

    def test_exact_threshold_activates(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="panic", net_delta=0.241, max_portfolio_delta=0.30) is True

    def test_below_threshold_no_activate(self):
        dh = DoomHedge()
        assert dh.should_activate(regime="panic", net_delta=0.24, max_portfolio_delta=0.30) is False


class TestDoomHedgeManagerProfitAllocation:

    @pytest.mark.asyncio
    async def test_process_profit_allocation_transfers(self):
        api = MagicMock()
        api.transfer_between_accounts = AsyncMock(return_value={"status": "ok"})

        mgr = DoomHedgeManager(
            exchange_api=api,
            allocation_rate_min=0.05,
            allocation_rate_max=0.10,
        )

        result = await mgr.process_profit_allocation(100.0)

        assert result["status"] == "allocated"
        assert result["allocation_amount"] > 0
        assert 5.0 <= result["allocation_amount"] <= 10.0
        assert 0.05 <= result["rate"] <= 0.10
        api.transfer_between_accounts.assert_called_once()

    @pytest.mark.asyncio
    async def test_process_profit_allocation_zero_profit(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api)
        result = await mgr.process_profit_allocation(0.0)
        assert result["status"] == "skipped"

    @pytest.mark.asyncio
    async def test_process_profit_allocation_negative_profit(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api)
        result = await mgr.process_profit_allocation(-50.0)
        assert result["status"] == "skipped"


class TestDoomPutSelection:

    def test_find_doom_put_selects_lowest_abs_delta(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api, put_delta_max=0.02, put_min_dte=180)

        now = time.time()
        quotes = [
            OptionQuote(
                symbol="BTC-USD-80000-P-1",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="put",
                bid=0.3,
                ask=0.4,
                implied_vol=0.6,
                delta=-0.015,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
            OptionQuote(
                symbol="BTC-USD-80000-P-2",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="put",
                bid=0.2,
                ask=0.3,
                implied_vol=0.6,
                delta=-0.010,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
            OptionQuote(
                symbol="BTC-USD-80000-P-3",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="put",
                bid=0.1,
                ask=0.2,
                implied_vol=0.6,
                delta=-0.020,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
        ]

        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple(quotes),
        )

        result = mgr._find_doom_put(chain)
        assert result is not None
        assert result.symbol == "BTC-USD-80000-P-2"

    def test_find_doom_put_filters_by_delta(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api, put_delta_max=0.02, put_min_dte=180)

        now = time.time()
        quotes = [
            OptionQuote(
                symbol="BTC-USD-80000-P-high",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="put",
                bid=0.5,
                ask=0.6,
                implied_vol=0.6,
                delta=-0.05,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
        ]

        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple(quotes),
        )

        result = mgr._find_doom_put(chain)
        assert result is None

    def test_find_doom_put_filters_by_dte(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api, put_delta_max=0.02, put_min_dte=180)

        now = time.time()
        quotes = [
            OptionQuote(
                symbol="BTC-USD-80000-P-short",
                strike=80000.0,
                expiry=now + 30 * 86400,
                option_type="put",
                bid=0.3,
                ask=0.4,
                implied_vol=0.6,
                delta=-0.01,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
        ]

        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple(quotes),
        )

        result = mgr._find_doom_put(chain)
        assert result is None

    def test_find_doom_put_filters_by_volume(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api, put_delta_max=0.02, put_min_dte=180)

        now = time.time()
        quotes = [
            OptionQuote(
                symbol="BTC-USD-80000-P-novol",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="put",
                bid=0.3,
                ask=0.4,
                implied_vol=0.6,
                delta=-0.01,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=0.0,
            ),
        ]

        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple(quotes),
        )

        result = mgr._find_doom_put(chain)
        assert result is None

    def test_find_doom_put_filters_calls(self):
        api = MagicMock()
        mgr = DoomHedgeManager(exchange_api=api, put_delta_max=0.02, put_min_dte=180)

        now = time.time()
        quotes = [
            OptionQuote(
                symbol="BTC-USD-80000-C",
                strike=80000.0,
                expiry=now + 200 * 86400,
                option_type="call",
                bid=0.3,
                ask=0.4,
                implied_vol=0.6,
                delta=0.01,
                gamma=0.001,
                theta=-0.01,
                vega=5.0,
                open_interest=100.0,
                volume=10.0,
            ),
        ]

        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple(quotes),
        )

        result = mgr._find_doom_put(chain)
        assert result is None


class TestDoomPutPurchase:

    @pytest.mark.asyncio
    async def test_successful_put_purchase(self):
        api = MagicMock()
        api.get_option_chain = AsyncMock()
        api.submit_limit_order = AsyncMock(return_value=OrderResult(
            symbol="BTC-USD-80000-P",
            side=OrderSide.BUY,
            status="filled",
            filled_quantity=1.0,
            avg_fill_price=0.4,
            timestamp=time.time(),
        ))

        now = time.time()
        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple([
                OptionQuote(
                    symbol="BTC-USD-80000-P",
                    strike=80000.0,
                    expiry=now + 200 * 86400,
                    option_type="put",
                    bid=0.3,
                    ask=0.4,
                    implied_vol=0.6,
                    delta=-0.01,
                    gamma=0.001,
                    theta=-0.01,
                    vega=5.0,
                    open_interest=100.0,
                    volume=10.0,
                ),
            ]),
        )
        api.get_option_chain.return_value = chain

        mgr = DoomHedgeManager(exchange_api=api)
        mgr._pending_cash = 10.0

        result = await mgr._attempt_doom_put_purchase()

        assert result["status"] == "purchased"
        assert result["symbol"] == "BTC-USD-80000-P"
        assert mgr.consecutive_purchase_failures == 0
        assert len(mgr.held_puts) == 1
        assert mgr.pending_cash < 10.0

    @pytest.mark.asyncio
    async def test_force_attempt_bypasses_retry_check(self):
        api = MagicMock()
        api.get_option_chain = AsyncMock()
        api.submit_limit_order = AsyncMock(return_value=OrderResult(
            symbol="BTC-USD-80000-P",
            side=OrderSide.BUY,
            status="filled",
            filled_quantity=1.0,
            avg_fill_price=0.4,
            timestamp=time.time(),
        ))

        now = time.time()
        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=now,
            quotes=tuple([
                OptionQuote(
                    symbol="BTC-USD-80000-P",
                    strike=80000.0,
                    expiry=now + 200 * 86400,
                    option_type="put",
                    bid=0.3,
                    ask=0.4,
                    implied_vol=0.6,
                    delta=-0.01,
                    gamma=0.001,
                    theta=-0.01,
                    vega=5.0,
                    open_interest=100.0,
                    volume=10.0,
                ),
            ]),
        )
        api.get_option_chain.return_value = chain

        mgr = DoomHedgeManager(exchange_api=api)
        mgr._pending_cash = 10.0
        mgr._consecutive_purchase_failures = 3
        mgr._last_purchase_attempt_day = time.time() / 86400.0

        result = await mgr._attempt_doom_put_purchase(force_attempt=True)

        assert result["status"] == "purchased"


class TestConsecutiveFailureAlert:

    @pytest.mark.asyncio
    async def test_critical_alert_published_via_redis(self):
        api = MagicMock()
        api.get_option_chain = AsyncMock(side_effect=Exception("connection error"))

        redis_bus = MagicMock()

        mgr = DoomHedgeManager(
            exchange_api=api,
            failure_alert_days=7,
            redis_bus=redis_bus,
        )
        mgr._pending_cash = 10.0

        for _ in range(7):
            await mgr._attempt_doom_put_purchase(force_attempt=True)

        assert mgr.consecutive_purchase_failures >= 7
        redis_bus.publish.assert_called()
        alert_calls = [c for c in redis_bus.publish.call_args_list if c[0][0] == "system:alert"]
        assert len(alert_calls) > 0
        alert_msg = alert_calls[-1][0][1]
        assert alert_msg.get("alert_level") == "CRITICAL"

    @pytest.mark.asyncio
    async def test_no_critical_alert_before_threshold(self):
        api = MagicMock()
        api.get_option_chain = AsyncMock(side_effect=Exception("connection error"))

        redis_bus = MagicMock()

        mgr = DoomHedgeManager(
            exchange_api=api,
            failure_alert_days=7,
            redis_bus=redis_bus,
        )
        mgr._pending_cash = 10.0

        for _ in range(6):
            await mgr._attempt_doom_put_purchase(force_attempt=True)

        alert_calls = [c for c in redis_bus.publish.call_args_list if c[0][0] == "system:alert"]
        critical_calls = [c for c in alert_calls if c[0][1].get("alert_level") == "CRITICAL"]
        assert len(critical_calls) == 0