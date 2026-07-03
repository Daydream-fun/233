from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.layer4_execution.greeks_provider import GreeksData, GreeksProvider, _parse_option_symbol
from src.models.enums import OrderSide
from src.models.position_order import PositionData, OrderResult


@pytest.fixture
def mock_okx():
    api = MagicMock()
    api.get_option_chain = AsyncMock()
    api.get_ticker = AsyncMock()
    return api


def test_greeks_data_defaults():
    gd = GreeksData()
    assert gd.delta == 0.0
    assert gd.gamma == 0.0
    assert gd.theta == 0.0
    assert gd.vega == 0.0
    assert gd.dte == 0.0
    assert gd.is_valid is False
    assert gd.source == ""
    assert gd.cached_at == 0.0


def test_parse_option_symbol_valid():
    result = _parse_option_symbol("BTC-USD-250328-100000-C")
    assert result is not None
    assert result["underlying"] == "BTC-USD"
    assert result["strike"] == 100000.0
    assert result["option_type"] == "call"


def test_parse_option_symbol_put():
    result = _parse_option_symbol("BTC-USD-250328-95000-P")
    assert result is not None
    assert result["option_type"] == "put"
    assert result["strike"] == 95000.0


def test_parse_option_symbol_invalid():
    assert _parse_option_symbol("BTC-USDT") is None
    assert _parse_option_symbol("") is None
    assert _parse_option_symbol("BTC-USD-abc-100000-C") is None


@pytest.mark.asyncio
async def test_get_greeks_okx_api_success(mock_okx):
    from src.models.market_data import OptionChainData, OptionQuote

    quote = OptionQuote(
        symbol="BTC-USD-250328-100000-C",
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        option_type="call",
        delta=0.5,
        gamma=0.002,
        theta=-0.05,
        vega=15.0,
    )
    chain = OptionChainData(
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=(quote,),
    )
    mock_okx.get_option_chain.return_value = chain

    provider = GreeksProvider(okx_adapter=mock_okx, ttl=300.0)
    result = await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)

    assert result.is_valid is True
    assert result.source == "okx_api"
    assert result.delta == 0.5
    assert result.gamma == 0.002
    assert result.vega == 15.0
    assert result.dte > 0


@pytest.mark.asyncio
async def test_get_greeks_caches_underlying_price(mock_okx):
    from src.models.market_data import OptionChainData, OptionQuote

    quote = OptionQuote(
        symbol="BTC-USD-250328-100000-C",
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        option_type="call",
        delta=0.5,
        gamma=0.002,
        theta=-0.05,
        vega=15.0,
    )
    chain = OptionChainData(
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=(quote,),
    )
    mock_okx.get_option_chain.return_value = chain

    provider = GreeksProvider(okx_adapter=mock_okx, ttl=300.0)
    await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)

    assert provider._underlying_prices.get("BTC-USD") == 100000.0


@pytest.mark.asyncio
async def test_get_greeks_cache_hit(mock_okx):
    from src.models.market_data import OptionChainData, OptionQuote

    quote = OptionQuote(
        symbol="BTC-USD-250328-100000-C",
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        option_type="call",
        delta=0.5,
        gamma=0.002,
        theta=-0.05,
        vega=15.0,
    )
    chain = OptionChainData(
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=(quote,),
    )
    mock_okx.get_option_chain.return_value = chain

    provider = GreeksProvider(okx_adapter=mock_okx, ttl=300.0)
    result1 = await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)
    result2 = await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)

    assert result1 is result2
    mock_okx.get_option_chain.assert_called_once()


@pytest.mark.asyncio
async def test_get_greeks_cache_ttl_expiration(mock_okx):
    from src.models.market_data import OptionChainData, OptionQuote

    quote = OptionQuote(
        symbol="BTC-USD-250328-100000-C",
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        option_type="call",
        delta=0.5,
        gamma=0.002,
        theta=-0.05,
        vega=15.0,
    )
    chain = OptionChainData(
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=(quote,),
    )
    mock_okx.get_option_chain.return_value = chain

    provider = GreeksProvider(okx_adapter=mock_okx, ttl=1.0)
    result1 = await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)

    provider._cache["BTC-USD-250328-100000-C"] = (result1, time.time() - 2.0)

    result2 = await provider.get_greeks("BTC-USD-250328-100000-C", 100.0)

    assert mock_okx.get_option_chain.call_count == 2


@pytest.mark.asyncio
async def test_get_greeks_okx_fails_bs_fallback(mock_okx):
    mock_okx.get_option_chain.side_effect = Exception("API error")

    provider = GreeksProvider(okx_adapter=mock_okx, ttl=300.0, default_iv=0.6)
    provider.set_underlying_price("BTC-USD", 100000.0)

    result = await provider.get_greeks("BTC-USD-250328-100000-C", 5.0)

    assert result.is_valid is True
    assert result.source == "black_scholes"
    assert result.delta != 0.0
    assert result.dte > 0


@pytest.mark.asyncio
async def test_get_greeks_no_okx_bs_with_cached_price():
    provider = GreeksProvider(okx_adapter=None, ttl=300.0, default_iv=0.6)
    provider.set_underlying_price("BTC-USD", 100000.0)

    result = await provider.get_greeks("BTC-USD-250328-100000-C", 5.0)

    assert result.is_valid is True
    assert result.source == "black_scholes"


@pytest.mark.asyncio
async def test_get_greeks_both_fail_invalid():
    provider = GreeksProvider(okx_adapter=None, ttl=300.0)
    result = await provider.get_greeks("INVALID-SYMBOL", 100.0)

    assert result.is_valid is False
    assert result.source == "unavailable"


@pytest.mark.asyncio
async def test_get_greeks_bs_no_underlying_price_invalid():
    provider = GreeksProvider(okx_adapter=None, ttl=300.0)
    result = await provider.get_greeks("BTC-USD-250328-100000-C", 5.0)

    assert result.is_valid is False
    assert result.source == "unavailable"


@pytest.mark.asyncio
async def test_execution_engine_v2_with_greeks_provider(mock_okx):
    from src.models.market_data import OptionChainData, OptionQuote
    from src.layer4_execution.execution_engine import ExecutionEngineV2

    quote = OptionQuote(
        symbol="BTC-USD-250328-100000-C",
        strike=100000.0,
        expiry=time.time() + 30 * 86400,
        option_type="call",
        delta=0.45,
        gamma=0.003,
        theta=-0.02,
        vega=12.0,
    )
    chain = OptionChainData(
        underlying="BTC-USD",
        spot_price=100000.0,
        timestamp=time.time(),
        quotes=(quote,),
    )
    mock_okx.get_option_chain.return_value = chain
    mock_okx.get_orderbook = AsyncMock()
    mock_okx.submit_limit_order = AsyncMock()
    mock_okx.submit_market_order = AsyncMock()

    from src.layer4_execution.greeks_provider import GreeksProvider
    greeks_provider = GreeksProvider(okx_adapter=mock_okx)

    engine = ExecutionEngineV2(
        exchange=mock_okx,
        greeks_provider=greeks_provider,
    )

    assert engine._greeks_provider is greeks_provider


@pytest.mark.asyncio
async def test_execution_engine_v2_safe_mode_on_invalid_greeks():
    from src.layer4_execution.execution_engine import ExecutionEngineV2
    from src.layer4_execution.greeks_provider import GreeksProvider

    greeks_provider = GreeksProvider(okx_adapter=None, ttl=300.0)

    redis_bus = MagicMock()

    mock_exchange = MagicMock()
    mock_exchange.get_orderbook = AsyncMock()
    from src.models.market_data import OrderBookData, OrderBookLevel
    bids = (OrderBookLevel(price=50000.0, size=10.0),)
    asks = (OrderBookLevel(price=50001.0, size=10.0),)
    ob = OrderBookData(timestamp=time.time(), symbol="BTC-USD-250328-100000-C", bids=bids, asks=asks)
    mock_exchange.get_orderbook.return_value = ob
    fill_result = OrderResult(
        symbol="BTC-USD-250328-100000-C",
        side=OrderSide.BUY,
        status="filled",
        filled_quantity=1.0,
        avg_fill_price=5.0,
        timestamp=time.time(),
    )
    mock_exchange.submit_market_order = AsyncMock(return_value=fill_result)
    mock_exchange.submit_limit_order = AsyncMock(return_value=fill_result)

    engine = ExecutionEngineV2(
        exchange=mock_exchange,
        redis_bus=redis_bus,
        greeks_provider=greeks_provider,
    )
    engine._running = True

    greeks_data = GreeksData(is_valid=False, source="unavailable", cached_at=time.time())
    greeks_provider._cache["BTC-USD-250328-100000-C"] = (greeks_data, time.time())

    result = await engine.execute_order("BTC-USD-250328-100000-C", OrderSide.BUY, 1.0)

    assert engine._safe_mode is True
    alert_calls = redis_bus.publish.call_args_list
    system_alerts = [c for c in alert_calls if c[0][0] == "system:alert"]
    assert len(system_alerts) >= 1
    assert system_alerts[0][0][1]["level"] == "CRITICAL"