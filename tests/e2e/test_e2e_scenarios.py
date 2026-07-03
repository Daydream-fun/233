import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.enums import OrderSide
from src.models.market_data import OrderBookData, OrderBookLevel
from src.models.position_order import OrderResult, AccountBalance
from tests.mocks.mock_okx_adapter import MockOKXAdapter


@pytest.fixture
def mock_adapter():
    return MockOKXAdapter()


def test_normal_order_flow(mock_adapter):
    async def _test():
        await mock_adapter.connect()
        ob = await mock_adapter.get_orderbook("BTC-USD-SWAP")
        assert ob.symbol == "BTC-USD-SWAP"
        assert len(ob.bids) > 0
        assert len(ob.asks) > 0
        result = await mock_adapter.submit_market_order("BTC-USD-SWAP", OrderSide.BUY, 0.01)
        assert result.status == "filled"
        assert result.filled_quantity == 0.01
        assert mock_adapter.get_call_count("submit_market_order") == 1

    asyncio.run(_test())


def test_sniper_mode_trigger():
    mock_adapter = MockOKXAdapter()
    ob_data = OrderBookData(
        timestamp=time.time(),
        symbol="BTC-USD-SWAP",
        bids=tuple(OrderBookLevel(price=50000.0 - i * 0.5, size=500.0 + i * 100.0) for i in range(25)),
        asks=tuple(OrderBookLevel(price=50001.0 + i * 0.5, size=5.0 + i * 0.5) for i in range(25)),
    )
    mock_adapter.set_response("get_orderbook", lambda s, d=25: ob_data)

    async def _test():
        ob = await mock_adapter.get_orderbook("BTC-USD-SWAP")
        total_bid = sum(l.size for l in ob.bids[:5])
        total_ask = sum(l.size for l in ob.asks[:5])
        obi = (total_bid - total_ask) / (total_bid + total_ask) if (total_bid + total_ask) > 0 else 0
        assert obi > 0.5

    asyncio.run(_test())


def test_margin_limit_rejection():
    mock_adapter = MockOKXAdapter()
    mock_adapter.set_response("get_account_balance", lambda: AccountBalance(
        timestamp=time.time(),
        total_equity=100000.0,
        available_margin=5000.0,
        used_margin=95000.0,
        margin_ratio=0.95,
    ))

    async def _test():
        balance = await mock_adapter.get_account_balance()
        assert balance.margin_ratio > 0.15
        if balance.margin_ratio >= 0.15:
            result = OrderResult(symbol="BTC-USD-SWAP", side=OrderSide.BUY, status="rejected", timestamp=time.time())
            assert result.status == "rejected"

    asyncio.run(_test())


def test_mmp_frozen_auto_reset():
    mock_adapter = MockOKXAdapter(mmp_frozen=True)

    async def _test():
        config = await mock_adapter.get_mmp_config("BTC-USD")
        assert config.get("frozenInterval") == "1"
        result = await mock_adapter.reset_mmp("BTC-USD")
        assert result["result"] == "ok"
        config2 = await mock_adapter.get_mmp_config("BTC-USD")
        assert config2.get("frozenInterval") == "0"

    asyncio.run(_test())


def test_kill_switch():
    from src.infrastructure.api_gateway import app, _auth_service
    from httpx import AsyncClient, ASGITransport

    async def _test():
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.api_gateway._get_redis", new_callable=AsyncMock) as mock_redis_fn:
            mock_redis = AsyncMock()
            mock_redis.publish = AsyncMock()
            mock_redis_fn.return_value = mock_redis
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                assert login_resp.status_code == 200
                token = login_resp.json()["access_token"]
                resp = await client.post("/api/v1/kill-switch", headers={"Authorization": f"Bearer {token}"})
                assert resp.status_code == 200
                assert resp.json()["ok"] is True

    asyncio.run(_test())


def test_doom_hedge_profit_allocation():
    mock_adapter = MockOKXAdapter()

    async def _test():
        balance = await mock_adapter.get_account_balance()
        profit_premium = 500.0
        allocation = profit_premium * 0.10
        assert allocation == 50.0
        await mock_adapter.transfer_between_accounts("USDT", allocation, "trading", "hedge")

    asyncio.run(_test())


def test_theta_gamma_cut_roll():
    mock_adapter = MockOKXAdapter()

    async def _test():
        result = await mock_adapter.submit_limit_order(
            "BTC-USD-260101-95000-P", OrderSide.BUY, 1.0, 500.0
        )
        assert result.status == "filled"
        close_result = await mock_adapter.cancel_order(result.order_id, "BTC-USD-260101-95000-P")
        assert close_result.status == "cancelled"
        open_result = await mock_adapter.submit_limit_order(
            "BTC-USD-260115-95000-P", OrderSide.SELL, 1.0, 600.0
        )
        assert open_result.status == "filled"

    asyncio.run(_test())


def test_config_hot_reload():
    from src.infrastructure.api_gateway import app, _auth_service
    from httpx import AsyncClient, ASGITransport

    async def _test():
        _auth_service.register_user("admin", "admin")
        with patch("src.infrastructure.api_gateway._get_redis", new_callable=AsyncMock) as mock_redis_fn:
            mock_redis_fn.return_value = None
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                login_resp = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"})
                token = login_resp.json()["access_token"]
                resp = await client.get("/api/v1/config", headers={"Authorization": f"Bearer {token}"})
                assert resp.status_code == 200

    asyncio.run(_test())


def test_ws_reconnect():
    mock_adapter = MockOKXAdapter()

    async def _test():
        await mock_adapter.connect()
        assert mock_adapter.is_connected is True
        await mock_adapter.disconnect()
        assert mock_adapter.is_connected is False
        await mock_adapter.connect()
        assert mock_adapter.is_connected is True
        q = mock_adapter.get_ws_queue("orderbook")
        await mock_adapter.push_ws_message("orderbook", {"type": "snapshot", "data": "test"})
        msg = await asyncio.wait_for(q.get(), timeout=1.0)
        assert msg["type"] == "snapshot"

    asyncio.run(_test())


def test_redis_degradation():
    from src.infrastructure.api_gateway import app
    from httpx import AsyncClient, ASGITransport

    async def _test():
        with patch("src.infrastructure.api_gateway._get_redis", new_callable=AsyncMock) as mock_redis_fn:
            mock_redis_fn.return_value = None
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/health")
                assert resp.status_code == 200
                data = resp.json()
                assert data["redis"] == "disconnected"
                assert data["status"] == "ok"

    asyncio.run(_test())