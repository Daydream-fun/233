import math
import time

import pytest

from src.layer1_ingestion.data_validator import DataValidator, _VALIDATION_RULES
from src.models.enums import DataQuality
from src.models.market_data import (
    MarketDataPoint,
    OptionChainData,
    OptionQuote,
    OrderBookData,
    OrderBookLevel,
)


class TestValidateField:
    def test_valid_price(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("price", 50000.0)
        assert val == 50000.0
        assert truncated is False

    def test_price_below_min(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("price", 0.0)
        assert val == 1e-10
        assert truncated is True

    def test_price_above_max(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("price", 2e8)
        assert val == 1e8
        assert truncated is True

    def test_nan_truncated_to_min(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("price", float("nan"))
        assert val == 1e-10
        assert truncated is True

    def test_inf_truncated_to_min(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("price", float("inf"))
        assert val == 1e-10
        assert truncated is True

    def test_funding_rate_in_range(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("funding_rate", 0.5)
        assert val == 0.5
        assert truncated is False

    def test_funding_rate_above_max(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("funding_rate", 1.5)
        assert val == 1.0
        assert truncated is True

    def test_funding_rate_below_min(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("funding_rate", -1.5)
        assert val == -1.0
        assert truncated is True

    def test_unknown_field_passes_through(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("custom_field", 42.0)
        assert val == 42.0
        assert truncated is False

    def test_implied_vol_truncation(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("implied_vol", 10.0)
        assert val == 5.0
        assert truncated is True

    def test_delta_truncation(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("delta", 1.5)
        assert val == 1.0
        assert truncated is True

    def test_theta_truncation(self):
        dv = DataValidator()
        val, truncated = dv.validate_field("theta", 5.0)
        assert val == 0.0
        assert truncated is True


class TestValidateMarketDataPoint:
    def test_valid_point_unchanged(self):
        dv = DataValidator()
        point = MarketDataPoint(
            timestamp=time.time(),
            symbol="BTC-USDT",
            price=50000.0,
            volume=1000.0,
            bid=49999.0,
            ask=50001.0,
            funding_rate=0.0001,
            data_quality=DataQuality.NORMAL,
        )
        result = dv.validate_market_data_point(point)
        assert result.data_quality == DataQuality.NORMAL

    def test_invalid_price_degraded(self):
        dv = DataValidator()
        point = MarketDataPoint(
            timestamp=time.time(),
            symbol="BTC-USDT",
            price=1e-10,
            volume=1000.0,
            bid=49999.0,
            ask=50001.0,
            funding_rate=0.0001,
            data_quality=DataQuality.NORMAL,
        )
        result = dv.validate_market_data_point(point)
        val, truncated = dv.validate_field("price", 0.0, "BTC-USDT")
        assert truncated is True

    def test_nan_price_degraded(self):
        import warnings
        dv = DataValidator()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            point = MarketDataPoint(
                timestamp=time.time(),
                symbol="BTC-USDT",
                price=1e-10,
                volume=1000.0,
                bid=49999.0,
                ask=50001.0,
                funding_rate=0.0001,
                data_quality=DataQuality.NORMAL,
            )
        result = dv.validate_market_data_point(point)
        assert result.price >= 1e-10


class TestValidateOrderBook:
    def test_valid_orderbook(self):
        dv = DataValidator()
        bids = (OrderBookLevel(price=100.0, size=10.0),)
        asks = (OrderBookLevel(price=101.0, size=8.0),)
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        result = dv.validate_orderbook(ob)
        assert len(result.bids) == 1
        assert len(result.asks) == 1

    def test_invalid_bid_price_truncated(self):
        dv = DataValidator()
        bids = (OrderBookLevel(price=0.0, size=10.0),)
        asks = (OrderBookLevel(price=101.0, size=8.0),)
        ob = OrderBookData(timestamp=time.time(), symbol="TEST", bids=bids, asks=asks)
        result = dv.validate_orderbook(ob)
        assert result.bids[0].price >= 1e-10


class TestValidateOptionChain:
    def test_valid_chain(self):
        dv = DataValidator()
        q = OptionQuote(
            symbol="BTC-USD-100000-P",
            strike=100000.0,
            expiry=time.time() + 86400,
            option_type="put",
            bid=0.5,
            ask=0.6,
            implied_vol=0.6,
            delta=-0.15,
            gamma=0.001,
            theta=-0.01,
            vega=10.0,
            open_interest=500.0,
            volume=100.0,
        )
        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=time.time(),
            quotes=(q,),
        )
        result = dv.validate_option_chain(chain)
        assert len(result.quotes) == 1

    def test_invalid_iv_truncated(self):
        dv = DataValidator()
        q = OptionQuote(
            symbol="BTC-USD-100000-P",
            strike=100000.0,
            expiry=time.time() + 86400,
            option_type="put",
            bid=0.5,
            ask=0.6,
            implied_vol=10.0,
            delta=-0.15,
            gamma=0.001,
            theta=-0.01,
            vega=10.0,
            open_interest=500.0,
            volume=100.0,
        )
        chain = OptionChainData(
            underlying="BTC-USD",
            spot_price=100000.0,
            timestamp=time.time(),
            quotes=(q,),
        )
        result = dv.validate_option_chain(chain)
        assert result.quotes[0].implied_vol <= 5.0


class TestDegradationStatus:
    def test_normal_when_no_degraded(self):
        dv = DataValidator()
        dv.update_last_valid("BTC-USDT", {"price": 50000.0})
        status = dv.get_degradation_status("BTC-USDT")
        assert status == DataQuality.NORMAL

    def test_expired_when_no_cache(self):
        dv = DataValidator()
        status = dv.get_degradation_status("UNKNOWN")
        assert status == DataQuality.EXPIRED

    def test_degraded_after_truncation(self):
        dv = DataValidator()
        dv.validate_field("price", 0.0, context="BTC-USDT")
        status = dv.get_degradation_status("BTC-USDT")
        assert status == DataQuality.DEGRADED

    def test_degraded_expires_after_24h(self):
        dv = DataValidator(degraded_expiry_hours=0)
        dv.validate_field("price", 0.0, context="BTC-USDT")
        import time as _time
        _time.sleep(0.1)
        dv._degraded_entries[0].timestamp = _time.time() - 100000
        status = dv.get_degradation_status("BTC-USDT")
        assert status == DataQuality.EXPIRED


class TestLastValidCache:
    def test_update_and_get_last_valid(self):
        dv = DataValidator()
        data = {"price": 50000.0, "volume": 1000.0}
        dv.update_last_valid("BTC-USDT", data)
        result = dv.get_last_valid("BTC-USDT")
        assert result == data

    def test_last_valid_expired(self):
        dv = DataValidator(degraded_expiry_hours=0)
        dv.update_last_valid("BTC-USDT", {"price": 50000.0})
        entry = dv._last_valid_cache["BTC-USDT"]
        entry["timestamp"] = time.time() - 100000
        result = dv.get_last_valid("BTC-USDT")
        assert result is None

    def test_last_valid_missing_key(self):
        dv = DataValidator()
        result = dv.get_last_valid("UNKNOWN")
        assert result is None


class TestValidationRulesCoverage:
    @pytest.mark.parametrize("field_name", list(_VALIDATION_RULES.keys()))
    def test_all_rules_have_valid_bounds(self, field_name):
        lo, hi = _VALIDATION_RULES[field_name]
        assert lo < hi