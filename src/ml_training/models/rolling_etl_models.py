from enum import Enum
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple

from src.ml_training.models.data_models import IVResult


class FetchStatus(str, Enum):
    SUCCESS = "success"
    RETRY_EXHAUSTED = "retry_exhausted"
    FILE_CORRUPTED = "file_corrupted"
    DISK_FULL = "disk_full"
    SKIPPED = "skipped"


class DegradationReason(str, Enum):
    API_UNAVAILABLE = "api_unavailable"
    COINGECKO_FALLBACK = "coingecko_fallback"
    LAST_VALID_VALUE = "last_valid_value"
    INTERPOLATION_APPLIED = "interpolation_applied"
    DATA_FORMAT_CHANGE = "data_format_change"
    NO_CANDIDATES = "no_candidates"


@dataclass(frozen=True)
class MonthlyFetchResult:
    month: str
    local_path: str
    file_size_bytes: int
    download_duration_s: float
    status: FetchStatus
    error_message: Optional[str] = None


@dataclass(frozen=True)
class DegradationEvent:
    trigger_time: str
    reason: DegradationReason
    affected_months: Tuple[str, ...]
    fallback_source: str
    details: Optional[str] = None


@dataclass(frozen=True)
class ETLProgress:
    completed_months: Tuple[str, ...] = ()
    failed_months: Tuple[str, ...] = ()
    last_successful_month: Optional[str] = None


@dataclass(frozen=True)
class ETLMonthlyLog:
    month: str
    fetch_status: FetchStatus
    fetch_duration_s: float
    process_duration_s: float
    append_duration_s: float
    destroy_duration_s: float
    rows_processed: int
    features_written: int
    disk_freed_bytes: int
    memory_peak_mb: float
    cpu_utilization_pct: float
    degradation_events: Tuple[DegradationEvent, ...] = ()
    interpolation_count: int = 0
    error_message: Optional[str] = None


@dataclass(frozen=True)
class AppendResult:
    success: bool
    rows_written: int = 0
    fallback_path: Optional[str] = None


@dataclass(frozen=True)
class MonthlyFeatureMatrix:
    month: str
    dates: Tuple[str, ...]
    thirty_d_atm_iv: Tuple[float, ...]
    twenty_five_delta_skew: Tuple[float, ...]
    twenty_five_delta_skew_interpolated: Tuple[bool, ...]


@dataclass(frozen=True)
class RollingETLConfig:
    start_month: str = "2019-06"
    end_month: str = "2026-06"
    raw_data_dir: str = "/tmp/raw_data"
    parquet_path: str = "avv_features.parquet"
    progress_file: str = "etl_progress.json"
    degradation_file: str = "degradation_events.json"
    base_url: str = "https://datasets.deribit.com/options"
    max_retries: int = 3
    min_free_disk_gb: float = 5.0
    max_memory_gb: float = 16.0
    risk_free_rate: float = 0.05
    n_workers: Optional[int] = None
    max_ffill_gap: int = 5
    spline_boundary: int = 10
    macro_data_dir: str = "data/historical/macro"
    iv_floor_low: float = 0.05
    iv_floor_high: float = 5.0
    join_asof_tolerance: str = "1d"
    health_check_enabled: bool = True


@dataclass(frozen=True)
class ColumnStats:
    column_name: str
    null_ratio: float
    min_value: Optional[float]
    max_value: Optional[float]
    variance: Optional[float]
    is_constant: bool
    is_all_zero: bool
    extreme_value_warnings: Tuple[str, ...] = ()


@dataclass(frozen=True)
class HealthCheckReport:
    total_rows: int
    total_columns: int
    column_stats: Tuple[ColumnStats, ...]
    passed: bool
    failed_assertions: Tuple[str, ...] = ()


@dataclass(frozen=True)
class IVFloorEnforcementLog:
    strike: float
    timestamp: float
    original_iv: Optional[float]
    filled_iv: Optional[float]
    reason: str


@dataclass(frozen=True)
class MacroCSVSpec:
    filename: str
    value_columns: Tuple[str, ...]
    date_column: str = "date"


REQUIRED_MACRO_FILES: Tuple[MacroCSVSpec, ...] = (
    MacroCSVSpec(filename="DGS10.csv", value_columns=("dgs10",)),
    MacroCSVSpec(filename="SPX.csv", value_columns=("spx",)),
    MacroCSVSpec(filename="VIX.csv", value_columns=("vix",)),
    MacroCSVSpec(filename="FundingRate_OI.csv", value_columns=("funding_rate", "oi")),
)

PHYSICAL_RANGES: Dict[str, Tuple[float, float]] = {
    "30D_ATM_IV": (0.05, 5.0),
    "25_Delta_Skew": (-5.0, 5.0),
    "dgs10": (0.0, 30.0),
    "vix": (0.0, 100.0),
    "spx": (0.0, float("inf")),
    "funding_rate": (-1.0, 1.0),
    "oi": (0.0, float("inf")),
}