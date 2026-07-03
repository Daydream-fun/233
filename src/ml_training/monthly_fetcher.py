import asyncio
import os
import time
from typing import Optional

import aiohttp

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.disk_monitor import DiskMonitor
from src.ml_training.models.rolling_etl_models import MonthlyFetchResult, FetchStatus, RollingETLConfig

logger = setup_logger(__name__)

_RETRY_DELAYS = [2, 4, 8]
_CHUNK_SIZE = 8192


class MonthlyFetcher:
    def __init__(self, config: Optional[RollingETLConfig] = None):
        self._config = config or RollingETLConfig()
        self._raw_data_dir = self._config.raw_data_dir

    def build_remote_url(self, month: str) -> str:
        filename = f"{month}.csv.gz"
        return f"{self._config.base_url}/{filename}"

    def build_local_path(self, month: str) -> str:
        filename = f"{month}.csv.gz"
        return os.path.join(self._raw_data_dir, filename)

    async def fetch_monthly(self, month: str) -> MonthlyFetchResult:
        local_path = self.build_local_path(month)
        remote_url = self.build_remote_url(month)

        if not DiskMonitor.check_disk_space(
            self._raw_data_dir, min_free_gb=self._config.min_free_disk_gb
        ):
            free_gb = DiskMonitor.get_disk_usage(self._raw_data_dir)[2]
            return MonthlyFetchResult(
                month=month,
                local_path="",
                file_size_bytes=0,
                download_duration_s=0,
                status=FetchStatus.DISK_FULL,
                error_message=f"磁盘剩余空间不足: {free_gb:.1f}GB",
            )

        self._cleanup_residual(local_path)

        os.makedirs(self._raw_data_dir, exist_ok=True)

        result = await self._fetch_with_retry(month, remote_url, local_path)
        return result

    async def _fetch_with_retry(
        self, month: str, remote_url: str, local_path: str
    ) -> MonthlyFetchResult:
        last_error = ""
        for attempt in range(self._config.max_retries):
            try:
                start_time = time.monotonic()

                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        remote_url,
                        timeout=aiohttp.ClientTimeout(total=300),
                    ) as resp:
                        if resp.status != 200:
                            raise RuntimeError(f"HTTP {resp.status}")

                        with open(local_path, "wb") as f:
                            async for chunk in resp.content.iter_chunked(_CHUNK_SIZE):
                                f.write(chunk)

                duration = time.monotonic() - start_time
                file_size = os.path.getsize(local_path)

                if file_size == 0:
                    os.remove(local_path)
                    raise RuntimeError("下载文件为空")

                logger.info(
                    "month_fetch_success",
                    month=month,
                    file_size_mb=round(file_size / (1024 ** 2), 2),
                    duration_s=round(duration, 2),
                )

                return MonthlyFetchResult(
                    month=month,
                    local_path=local_path,
                    file_size_bytes=file_size,
                    download_duration_s=duration,
                    status=FetchStatus.SUCCESS,
                    error_message=None,
                )

            except Exception as e:
                last_error = str(e)
                delay = _RETRY_DELAYS[attempt] if attempt < len(_RETRY_DELAYS) else _RETRY_DELAYS[-1]
                logger.warn(
                    "fetch_retry",
                    month=month,
                    attempt=attempt + 1,
                    max_retries=self._config.max_retries,
                    delay_s=delay,
                    error=last_error,
                )
                if os.path.exists(local_path):
                    try:
                        os.remove(local_path)
                    except OSError:
                        pass
                if attempt < self._config.max_retries - 1:
                    await asyncio.sleep(delay)

        logger.error("fetch_retry_exhausted", month=month)
        return MonthlyFetchResult(
            month=month,
            local_path="",
            file_size_bytes=0,
            download_duration_s=0,
            status=FetchStatus.RETRY_EXHAUSTED,
            error_message=f"连续{self._config.max_retries}次下载失败: {last_error}",
        )

    def _cleanup_residual(self, local_path: str) -> None:
        if os.path.exists(local_path):
            logger.warn("residual_file_detected", path=local_path)
            try:
                os.remove(local_path)
            except OSError as e:
                logger.error("residual_cleanup_failed", path=local_path, error=str(e))