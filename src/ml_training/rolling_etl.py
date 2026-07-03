import asyncio
import os
import time
import psutil
from datetime import datetime
from dateutil.relativedelta import relativedelta
from typing import List, Optional

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.progress_store import ETLProgressStore
from src.ml_training.infrastructure.degradation_store import DegradationEventStore
from src.ml_training.monthly_fetcher import MonthlyFetcher
from src.ml_training.deribit_api_fetcher import DeribitAPIFetcher
from src.ml_training.multi_core_processor import MultiCoreProcessor
from src.ml_training.feature_appender import FeatureAppender, MacroFeatureCollector
from src.ml_training.sandbox_destroyer import SandboxDestroyer
from src.ml_training.iv_floor_enforcer import IVFloorEnforcer
from src.ml_training.static_macro_injector import StaticMacroInjector
from src.ml_training.feature_matrix_validator import FeatureMatrixValidator
from src.ml_training.models.rolling_etl_models import (
    RollingETLConfig,
    FetchStatus,
    ETLMonthlyLog,
    DegradationEvent,
)

logger = setup_logger(__name__)


class RollingETLPipeline:
    def __init__(self, config: Optional[RollingETLConfig] = None, use_api: bool = True):
        self._config = config or RollingETLConfig()
        self._progress_store = ETLProgressStore(self._config.progress_file)
        self._degradation_store = DegradationEventStore(self._config.degradation_file)
        self._use_api = use_api
        if use_api:
            self._fetcher = DeribitAPIFetcher(self._config)
        else:
            self._fetcher = MonthlyFetcher(self._config)
        self._iv_floor_enforcer = IVFloorEnforcer(
            iv_floor_low=self._config.iv_floor_low,
            iv_floor_high=self._config.iv_floor_high,
        )
        self._macro_injector = StaticMacroInjector(
            macro_dir=self._config.macro_data_dir,
            join_asof_tolerance=self._config.join_asof_tolerance,
        )
        self._validator = FeatureMatrixValidator()
        self._processor = MultiCoreProcessor(self._config, iv_floor_enforcer=self._iv_floor_enforcer)
        self._macro_collector = MacroFeatureCollector(
            config=self._config, degradation_store=self._degradation_store
        )
        self._appender = FeatureAppender(
            config=self._config,
            macro_collector=self._macro_collector,
            degradation_store=self._degradation_store,
            static_macro_injector=self._macro_injector,
            feature_matrix_validator=self._validator,
        )

    async def run_monthly_iteration(self) -> None:
        all_months = self._generate_month_range(
            self._config.start_month, self._config.end_month
        )
        completed = self._progress_store.get_completed_months()
        pending = [m for m in all_months if m not in completed]

        logger.info(
            "etl_pipeline_start",
            total_months=len(all_months),
            completed=len(completed),
            pending=len(pending),
        )

        self._macro_injector.precheck()

        for month in pending:
            logger.info("month_iteration_start", current_month=month)
            fetch_duration = 0.0
            process_duration = 0.0
            append_duration = 0.0
            destroy_duration = 0.0
            rows_processed = 0
            features_written = 0
            disk_freed = 0
            fetch_status = FetchStatus.SKIPPED
            error_msg = None

            try:
                # Stage 1: Fetch
                t0 = time.monotonic()
                fetch_result = await self._fetcher.fetch_monthly(month)
                fetch_duration = time.monotonic() - t0
                fetch_status = fetch_result.status

                if fetch_result.status != FetchStatus.SUCCESS:
                    logger.error(
                        "fetch_failed_skip_month",
                        month=month,
                        status=fetch_result.status.value,
                        error=fetch_result.error_message,
                    )
                    self._progress_store.record_month_failure(month)
                    self._record_monthly_log(
                        month, fetch_status, fetch_duration, process_duration,
                        append_duration, destroy_duration, rows_processed,
                        features_written, disk_freed, error_msg=fetch_result.error_message,
                    )
                    continue

                # Stage 2: Process
                t0 = time.monotonic()
                monthly_features = self._processor.process_monthly_data(
                    month, fetch_result.local_path
                )
                process_duration = time.monotonic() - t0
                rows_processed = len(monthly_features.dates)

                # Stage 3: Append
                t0 = time.monotonic()
                append_result = await self._appender.append_features(
                    month, monthly_features
                )
                append_duration = time.monotonic() - t0
                features_written = append_result.rows_written

                # Stage 4: Destroy (only on append success)
                if append_result.success:
                    t0 = time.monotonic()
                    disk_freed = SandboxDestroyer.destroy_sandbox(
                        fetch_result.local_path, self._config.raw_data_dir
                    )
                    destroy_duration = time.monotonic() - t0
                    self._progress_store.record_month_success(month)
                else:
                    logger.warn("append_failed_retain_raw", month=month)
                    self._progress_store.record_month_failure(month)

            except Exception as e:
                error_msg = str(e)
                logger.error("month_iteration_exception", month=month, error=error_msg)
                self._progress_store.record_month_failure(month)

            self._record_monthly_log(
                month, fetch_status, fetch_duration, process_duration,
                append_duration, destroy_duration, rows_processed,
                features_written, disk_freed, error_msg=error_msg,
            )

        logger.info("etl_pipeline_complete")
        if self._use_api and hasattr(self._fetcher, 'close'):
            await self._fetcher.close()

    @staticmethod
    def _generate_month_range(start_month: str, end_month: str) -> List[str]:
        months = []
        try:
            current = datetime.strptime(start_month, "%Y-%m")
            end = datetime.strptime(end_month, "%Y-%m")
        except ValueError:
            return months

        while current <= end:
            months.append(current.strftime("%Y-%m"))
            current = current + relativedelta(months=1)

        return months

    def _record_monthly_log(
        self,
        month: str,
        fetch_status: FetchStatus,
        fetch_duration_s: float,
        process_duration_s: float,
        append_duration_s: float,
        destroy_duration_s: float,
        rows_processed: int,
        features_written: int,
        disk_freed_bytes: int,
        error_msg: Optional[str] = None,
    ) -> None:
        mem_mb = psutil.Process().memory_info().rss / (1024 ** 2)
        cpu_pct = psutil.cpu_percent(interval=0.1)

        log_entry = ETLMonthlyLog(
            month=month,
            fetch_status=fetch_status,
            fetch_duration_s=round(fetch_duration_s, 3),
            process_duration_s=round(process_duration_s, 3),
            append_duration_s=round(append_duration_s, 3),
            destroy_duration_s=round(destroy_duration_s, 3),
            rows_processed=rows_processed,
            features_written=features_written,
            disk_freed_bytes=disk_freed_bytes,
            memory_peak_mb=round(mem_mb, 2),
            cpu_utilization_pct=round(cpu_pct, 1),
            error_message=error_msg,
        )

        logger.info(
            "etl_monthly_log",
            month=log_entry.month,
            fetch_status=log_entry.fetch_status.value,
            fetch_duration_s=log_entry.fetch_duration_s,
            process_duration_s=log_entry.process_duration_s,
            append_duration_s=log_entry.append_duration_s,
            destroy_duration_s=log_entry.destroy_duration_s,
            rows_processed=log_entry.rows_processed,
            features_written=log_entry.features_written,
            disk_freed_mb=round(log_entry.disk_freed_bytes / (1024 ** 2), 2),
            memory_peak_mb=log_entry.memory_peak_mb,
            cpu_utilization_pct=log_entry.cpu_utilization_pct,
            error=log_entry.error_message,
        )