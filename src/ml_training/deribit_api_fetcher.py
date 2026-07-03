import asyncio
import os
import time
import gzip
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor

import requests

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.disk_monitor import DiskMonitor
from src.ml_training.models.rolling_etl_models import MonthlyFetchResult, FetchStatus, RollingETLConfig

logger = setup_logger(__name__)

_API_BASE = "https://test.deribit.com/api/v2/public"
_RETRY_DELAYS = [2, 4, 8]
_RATE_LIMIT_DELAY = 0.12
_MAX_WORKERS = 8


class DeribitAPIFetcher:
    def __init__(self, config: Optional[RollingETLConfig] = None):
        self._config = config or RollingETLConfig()
        self._raw_data_dir = self._config.raw_data_dir
        self._session = requests.Session()
        self._executor = ThreadPoolExecutor(max_workers=_MAX_WORKERS)

    async def close(self):
        self._session.close()
        self._executor.shutdown(wait=False)

    async def fetch_monthly(self, month: str) -> MonthlyFetchResult:
        local_path = os.path.join(self._raw_data_dir, f"{month}.csv.gz")

        if not DiskMonitor.check_disk_space(self._raw_data_dir, min_free_gb=self._config.min_free_disk_gb):
            free_gb = DiskMonitor.get_disk_usage(self._raw_data_dir)[2]
            return MonthlyFetchResult(
                month=month, local_path="", file_size_bytes=0,
                download_duration_s=0, status=FetchStatus.DISK_FULL,
                error_message=f"磁盘剩余空间不足: {free_gb:.1f}GB",
            )

        os.makedirs(self._raw_data_dir, exist_ok=True)
        if os.path.exists(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass

        start_time = time.monotonic()
        try:
            rows = await self._fetch_month_data(month)
            if not rows:
                return MonthlyFetchResult(
                    month=month, local_path="", file_size_bytes=0,
                    download_duration_s=time.monotonic() - start_time,
                    status=FetchStatus.FILE_CORRUPTED,
                    error_message=f"月份{month}无可用期权数据",
                )

            self._write_csv_gz(local_path, rows)
            duration = time.monotonic() - start_time
            file_size = os.path.getsize(local_path)

            logger.info(
                "api_fetch_success", month=month,
                file_size_mb=round(file_size / (1024 ** 2), 2),
                rows=len(rows), duration_s=round(duration, 2),
            )

            return MonthlyFetchResult(
                month=month, local_path=local_path,
                file_size_bytes=file_size, download_duration_s=duration,
                status=FetchStatus.SUCCESS, error_message=None,
            )

        except Exception as e:
            if os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except OSError:
                    pass
            logger.error("api_fetch_failed", month=month, error=str(e))
            return MonthlyFetchResult(
                month=month, local_path="", file_size_bytes=0,
                download_duration_s=time.monotonic() - start_time,
                status=FetchStatus.RETRY_EXHAUSTED,
                error_message=str(e),
            )

    async def _fetch_month_data(self, month: str) -> List[Dict[str, Any]]:
        instruments = await self._run_in_thread(self._get_option_instruments)
        if not instruments:
            return []

        month_start_dt = datetime.strptime(month, "%Y-%m").replace(tzinfo=timezone.utc)
        if month_start_dt.month == 12:
            month_end_dt = datetime(month_start_dt.year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            month_end_dt = datetime(month_start_dt.year, month_start_dt.month + 1, 1, tzinfo=timezone.utc)

        start_ts_ms = int(month_start_dt.timestamp() * 1000)
        end_ts_ms = int(month_end_dt.timestamp() * 1000)

        filtered = []
        for inst in instruments:
            expiry = inst.get("expiration_timestamp", 0)
            if isinstance(expiry, (int, float)):
                if start_ts_ms - 90 * 86400000 <= expiry <= end_ts_ms + 90 * 86400000:
                    filtered.append(inst)

        if not filtered:
            filtered = instruments[:200]

        logger.info(
            "fetching_instruments", month=month,
            total=len(instruments), filtered=len(filtered),
        )

        rows = []
        batch_size = 5
        for i in range(0, len(filtered), batch_size):
            batch = filtered[i:i + batch_size]
            tasks = [self._run_in_thread(self._fetch_orderbook, inst) for inst in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, dict):
                    rows.append(result)
            await asyncio.sleep(_RATE_LIMIT_DELAY)

        return rows

    def _get_option_instruments(self) -> List[Dict[str, Any]]:
        for attempt in range(3):
            try:
                url = f"{_API_BASE}/get_instruments"
                params = {"currency": "BTC", "kind": "option", "expired": "false"}
                resp = self._session.get(url, params=params, timeout=30)
                if resp.status_code == 200:
                    data = resp.json()
                    return data.get("result", [])
            except Exception as e:
                logger.warn("instruments_fetch_retry", attempt=attempt + 1, error=str(e))
                time.sleep(_RETRY_DELAYS[min(attempt, 2)])
        return []

    def _fetch_orderbook(self, instrument: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        inst_name = instrument.get("instrument_name", "")
        try:
            url = f"{_API_BASE}/get_order_book"
            params = {"instrument_name": inst_name, "depth": 1}
            resp = self._session.get(url, params=params, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                result = data.get("result", {})
                return self._parse_orderbook(result, instrument)
        except Exception:
            pass
        return None

    @staticmethod
    def _parse_orderbook(ob: Dict[str, Any], instrument: Dict[str, Any]) -> Dict[str, Any]:
        inst_name = ob.get("instrument_name", instrument.get("instrument_name", ""))
        parts = inst_name.split("-")
        strike = 0.0
        option_type = "put"
        if len(parts) >= 4:
            try:
                strike = float(parts[2])
            except ValueError:
                pass
            option_type = "call" if parts[-1] == "C" else "put"

        expiry_ts = ob.get("expiration_timestamp", instrument.get("expiration_timestamp", 0))
        if isinstance(expiry_ts, (int, float)):
            expiry_ts = float(expiry_ts) / 1000.0
        else:
            expiry_ts = 0.0

        timestamp = ob.get("timestamp", 0)
        if isinstance(timestamp, (int, float)):
            timestamp = float(timestamp) / 1000.0
        else:
            timestamp = 0.0

        return {
            "timestamp": timestamp,
            "instrument_name": inst_name,
            "underlying_price": ob.get("underlying_price", 0.0),
            "strike": strike,
            "option_type": option_type,
            "expiry_ts": expiry_ts,
            "mark_price": ob.get("mark_price", 0.0),
            "best_bid": ob.get("best_bid_price", 0.0),
            "best_ask": ob.get("best_ask_price", 0.0),
            "open_interest": ob.get("open_interest", 0.0),
        }

    async def _run_in_thread(self, func, *args):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self._executor, func, *args)

    @staticmethod
    def _write_csv_gz(path: str, rows: List[Dict[str, Any]]) -> None:
        if not rows:
            return
        header = "timestamp,instrument_name,underlying_price,strike,option_type,expiry_ts,mark_price,best_bid,best_ask,open_interest"
        lines = [header]
        for row in rows:
            lines.append(
                f"{row.get('timestamp', 0)},{row.get('instrument_name', '')},"
                f"{row.get('underlying_price', 0)},{row.get('strike', 0)},"
                f"{row.get('option_type', '')},{row.get('expiry_ts', 0)},"
                f"{row.get('mark_price', 0)},{row.get('best_bid', 0)},"
                f"{row.get('best_ask', 0)},{row.get('open_interest', 0)}"
            )
        content = "\n".join(lines)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(content)
