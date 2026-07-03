from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_get_positions_returns_data_from_redis():
    snapshot = {
        "net_delta": 0.15,
        "net_gamma": 0.003,
        "net_vega": 45.0,
        "position_count": 1,
        "positions": {
            "BTC-USD-250328-100000-C": {
                "symbol": "BTC-USD-250328-100000-C",
                "side": "BUY",
                "quantity": 1.0,
                "entry_price": 5.0,
                "current_price": 5.5,
                "unrealized_pnl": 0.5,
                "delta": 0.45,
                "gamma": 0.003,
                "vega": 12.0,
                "dte": 30.0,
            }
        },
        "timestamp": time.time(),
    }
    wrapped = {
        "schema_version": "1.0",
        "payload": snapshot,
        "timestamp": time.time(),
    }
    raw_value = json.dumps(wrapped)

    with patch("src.infrastructure.api_gateway._get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=raw_value)
        mock_get_redis.return_value = mock_redis

        from src.infrastructure.api_gateway import get_positions
        result = await get_positions()

        assert isinstance(result, list)
        assert len(result) == 1
        assert result[0]["symbol"] == "BTC-USD-250328-100000-C"
        assert result[0]["delta"] == 0.45


@pytest.mark.asyncio
async def test_get_positions_redis_unavailable_returns_empty():
    with patch("src.infrastructure.api_gateway._get_redis") as mock_get_redis:
        mock_get_redis.return_value = None

        from src.infrastructure.api_gateway import get_positions
        result = await get_positions()

        assert result == []


@pytest.mark.asyncio
async def test_get_positions_redis_returns_none():
    with patch("src.infrastructure.api_gateway._get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_get_redis.return_value = mock_redis

        from src.infrastructure.api_gateway import get_positions
        result = await get_positions()

        assert result == []


@pytest.mark.asyncio
async def test_get_positions_malformed_data_returns_empty():
    with patch("src.infrastructure.api_gateway._get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value="not-json")
        mock_get_redis.return_value = mock_redis

        from src.infrastructure.api_gateway import get_positions
        result = await get_positions()

        assert result == []


@pytest.mark.asyncio
async def test_get_positions_empty_positions():
    snapshot = {
        "net_delta": 0.0,
        "net_gamma": 0.0,
        "net_vega": 0.0,
        "position_count": 0,
        "positions": {},
        "timestamp": time.time(),
    }
    wrapped = {
        "schema_version": "1.0",
        "payload": snapshot,
        "timestamp": time.time(),
    }
    raw_value = json.dumps(wrapped)

    with patch("src.infrastructure.api_gateway._get_redis") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=raw_value)
        mock_get_redis.return_value = mock_redis

        from src.infrastructure.api_gateway import get_positions
        result = await get_positions()

        assert result == []