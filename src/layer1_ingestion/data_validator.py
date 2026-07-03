import math
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import structlog

from src.models.enums import DataQuality
from src.models.market_data import MarketDataPoint, OptionChainData, OrderBookData

logger = structlog.get_logger(__name__)

_VALIDATION_RULES: Dict[str, Tuple[float, float]] = {
    "price": (1e-10, 1e8),
    "volume": (0.0, 1e12),
    "bid": (1e-10, 1e8),
    "ask": (1e-10, 1e8),
    "funding_rate": (-1.0, 1.0),
    "implied_vol": (0.0, 5.0),
    "delta": (-1.0, 1.0),
    "gamma": (0.0, 1e6),
    "theta": (-1e6, 0.0),
    "vega": (0.0, 1e6),
    "dvol": (0.0, 200.0),
    "skew_25d": (-1.0, 1.0),
    "spread_bps": (0.0, 1e6),
    "strike": (1e-10, 1e8),
    "open_interest": (0.0, 1e12),
}

_DEGRADED_EXPIRY_SECONDS = 86400


@dataclass
class _DegradedEntry:
    key: str
    field: str
    timestamp: float
    original_value: float
    truncated_value: float


class DataValidator:

    def __init__(
        self,
        rules: Optional[Dict[str, Tuple[float, float]]] = None,
        degraded_expiry_hours: int = 24,
    ) -> None:
        self._rules = rules or _VALIDATION_RULES
        self._degraded_expiry_seconds = degraded_expiry_hours * 3600
        self._degraded_entries: List[_DegradedEntry] = []
        self._last_valid_cache: Dict[str, Dict[str, Any]] = {}

    def validate_field(
        self,
        field_name: str,
        value: float,
        context: str = "",
    ) -> Tuple[float, bool]:
        if field_name not in self._rules:
            return value, False
        lo, hi = self._rules[field_name]
        if math.isnan(value) or math.isinf(value):
            logger.warning(
                "validator.nan_inf_truncated",
                field=field_name,
                context=context,
                original=value,
                truncated=lo,
            )
            self._record_degraded(context, field_name, value, lo)
            return lo, True
        if value < lo:
            logger.warning(
                "validator.below_min_truncated",
                field=field_name,
                context=context,
                original=value,
                min=lo,
                truncated=lo,
            )
            self._record_degraded(context, field_name, value, lo)
            return lo, True
        if value > hi:
            logger.warning(
                "validator.above_max_truncated",
                field=field_name,
                context=context,
                original=value,
                max=hi,
                truncated=hi,
            )
            self._record_degraded(context, field_name, value, hi)
            return hi, True
        return value, False

    def validate_market_data_point(self, point: MarketDataPoint) -> MarketDataPoint:
        price, _ = self.validate_field("price", point.price, point.symbol)
        volume, _ = self.validate_field("volume", point.volume, point.symbol)
        bid, _ = self.validate_field("bid", point.bid, point.symbol)
        ask, _ = self.validate_field("ask", point.ask, point.symbol)
        funding_rate, _ = self.validate_field("funding_rate", point.funding_rate, point.symbol)

        quality = point.data_quality
        if any(v != orig for v, orig in [
            (price, point.price),
            (volume, point.volume),
            (bid, point.bid),
            (ask, point.ask),
            (funding_rate, point.funding_rate),
        ]):
            quality = DataQuality.DEGRADED

        return MarketDataPoint(
            schema_version=point.schema_version,
            timestamp=point.timestamp,
            symbol=point.symbol,
            price=price,
            volume=volume,
            bid=bid,
            ask=ask,
            funding_rate=funding_rate,
            data_quality=quality,
        )

    def validate_orderbook(self, ob: OrderBookData) -> OrderBookData:
        from src.models.market_data import OrderBookLevel

        validated_bids = []
        for level in ob.bids:
            p, _ = self.validate_field("bid", level.price, ob.symbol)
            s, _ = self.validate_field("volume", level.size, ob.symbol)
            validated_bids.append(OrderBookLevel(price=p, size=s))

        validated_asks = []
        for level in ob.asks:
            p, _ = self.validate_field("ask", level.price, ob.symbol)
            s, _ = self.validate_field("volume", level.size, ob.symbol)
            validated_asks.append(OrderBookLevel(price=p, size=s))

        return OrderBookData(
            schema_version=ob.schema_version,
            timestamp=ob.timestamp,
            symbol=ob.symbol,
            bids=tuple(validated_bids),
            asks=tuple(validated_asks),
        )

    def validate_option_chain(self, chain: OptionChainData) -> OptionChainData:
        from src.models.market_data import OptionQuote

        spot, _ = self.validate_field("price", chain.spot_price, chain.underlying)
        validated_quotes = []
        for q in chain.quotes:
            strike, _ = self.validate_field("strike", q.strike, q.symbol)
            bid, _ = self.validate_field("bid", q.bid, q.symbol)
            ask, _ = self.validate_field("ask", q.ask, q.symbol)
            iv, _ = self.validate_field("implied_vol", q.implied_vol, q.symbol)
            delta, _ = self.validate_field("delta", q.delta, q.symbol)
            gamma, _ = self.validate_field("gamma", q.gamma, q.symbol)
            theta, _ = self.validate_field("theta", q.theta, q.symbol)
            vega, _ = self.validate_field("vega", q.vega, q.symbol)
            oi, _ = self.validate_field("open_interest", q.open_interest, q.symbol)
            vol, _ = self.validate_field("volume", q.volume, q.symbol)
            validated_quotes.append(
                OptionQuote(
                    schema_version=q.schema_version,
                    symbol=q.symbol,
                    strike=strike,
                    expiry=q.expiry,
                    option_type=q.option_type,
                    bid=bid,
                    ask=ask,
                    implied_vol=iv,
                    delta=delta,
                    gamma=gamma,
                    theta=theta,
                    vega=vega,
                    open_interest=oi,
                    volume=vol,
                )
            )
        return OptionChainData(
            schema_version=chain.schema_version,
            underlying=chain.underlying,
            spot_price=spot,
            timestamp=chain.timestamp,
            quotes=tuple(validated_quotes),
        )

    def get_degradation_status(self, key: str) -> DataQuality:
        self._cleanup_expired()
        has_degraded = any(e.key == key for e in self._degraded_entries)
        if not has_degraded:
            if key in self._last_valid_cache:
                return DataQuality.NORMAL
            return DataQuality.EXPIRED
        oldest = None
        for e in self._degraded_entries:
            if e.key == key:
                if oldest is None or e.timestamp < oldest:
                    oldest = e.timestamp
        if oldest is not None and (time.time() - oldest) > self._degraded_expiry_seconds:
            return DataQuality.EXPIRED
        return DataQuality.DEGRADED

    def update_last_valid(self, key: str, data: Dict[str, Any]) -> None:
        self._last_valid_cache[key] = {"data": data, "timestamp": time.time()}

    def get_last_valid(self, key: str) -> Optional[Dict[str, Any]]:
        entry = self._last_valid_cache.get(key)
        if entry is None:
            return None
        if time.time() - entry["timestamp"] > self._degraded_expiry_seconds:
            del self._last_valid_cache[key]
            return None
        return entry["data"]

    def _record_degraded(
        self,
        context: str,
        field_name: str,
        original_value: float,
        truncated_value: float,
    ) -> None:
        self._degraded_entries.append(
            _DegradedEntry(
                key=context,
                field=field_name,
                timestamp=time.time(),
                original_value=original_value,
                truncated_value=truncated_value,
            )
        )

    def _cleanup_expired(self) -> None:
        cutoff = time.time() - self._degraded_expiry_seconds
        self._degraded_entries = [e for e in self._degraded_entries if e.timestamp > cutoff]