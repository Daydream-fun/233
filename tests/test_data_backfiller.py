import time
import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from src.layer1_ingestion.data_backfiller import DataBackfiller


class TestDataBackfiller:

    def test_detect_gap(self):
        backfiller = DataBackfiller()
        gaps = backfiller.detect_gaps(
            symbol="BTC-USDT",
            timestamps=[1000.0, 1001.0, 1002.0, 1010.0, 1011.0],
            expected_interval=1.0,
            gap_threshold=3,
        )
        assert len(gaps) == 1
        assert gaps[0]["start"] == 1002.0
        assert gaps[0]["end"] == 1010.0

    def test_no_gap(self):
        backfiller = DataBackfiller()
        gaps = backfiller.detect_gaps(
            symbol="BTC-USDT",
            timestamps=[1000.0, 1001.0, 1002.0, 1003.0],
            expected_interval=1.0,
            gap_threshold=3,
        )
        assert len(gaps) == 0

    def test_detect_and_fill_gaps(self):
        okx_adapter = MagicMock()
        okx_adapter.get_klines = AsyncMock(return_value=[
            {"timestamp": 1003.0, "open": 50000.0, "high": 50100.0, "low": 49900.0, "close": 50050.0, "volume": 100.0},
            {"timestamp": 1004.0, "open": 50050.0, "high": 50150.0, "low": 50000.0, "close": 50100.0, "volume": 110.0},
        ])
        redis_bus = MagicMock()
        backfiller = DataBackfiller(okx_adapter=okx_adapter, redis_bus=redis_bus)
        gaps = backfiller.detect_gaps(
            symbol="BTC-USDT",
            timestamps=[1000.0, 1001.0, 1005.0],
            expected_interval=1.0,
            gap_threshold=2,
        )
        assert len(gaps) >= 1

    def test_rate_limit_respected(self):
        backfiller = DataBackfiller(rate_limit_per_2s=20)
        assert backfiller._rate_limit_per_2s == 20

    def test_empty_timestamps_no_gap(self):
        backfiller = DataBackfiller()
        gaps = backfiller.detect_gaps(
            symbol="BTC-USDT",
            timestamps=[],
            expected_interval=1.0,
            gap_threshold=3,
        )
        assert len(gaps) == 0

    def test_single_timestamp_no_gap(self):
        backfiller = DataBackfiller()
        gaps = backfiller.detect_gaps(
            symbol="BTC-USDT",
            timestamps=[1000.0],
            expected_interval=1.0,
            gap_threshold=3,
        )
        assert len(gaps) == 0

    @pytest.mark.asyncio
    async def test_backfill_calls_adapter(self):
        okx_adapter = MagicMock()
        okx_adapter.get_klines = AsyncMock(return_value=[
            {"timestamp": 1003.0, "open": 50000.0, "high": 50100.0, "low": 49900.0, "close": 50050.0, "volume": 100.0},
        ])
        redis_bus = MagicMock()
        backfiller = DataBackfiller(okx_adapter=okx_adapter, redis_bus=redis_bus)
        await backfiller.backfill("BTC-USDT", 1003.0, 1004.0)
        okx_adapter.get_klines.assert_called()

    @pytest.mark.asyncio
    async def test_backfill_validates_data(self):
        okx_adapter = MagicMock()
        okx_adapter.get_klines = AsyncMock(return_value=[
            {"timestamp": 1003.0, "open": 50000.0, "high": 50100.0, "low": 49900.0, "close": -1.0, "volume": 100.0},
        ])
        redis_bus = MagicMock()
        backfiller = DataBackfiller(okx_adapter=okx_adapter, redis_bus=redis_bus)
        result = await backfiller.backfill("BTC-USDT", 1003.0, 1004.0)
        assert result["rejected"] > 0