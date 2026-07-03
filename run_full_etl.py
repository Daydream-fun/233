import asyncio
import os
import sys
import time
import tempfile

from src.ml_training.synthetic_data_generator import SyntheticDataGenerator
from src.ml_training.multi_core_processor import MultiCoreProcessor
from src.ml_training.feature_appender import FeatureAppender
from src.ml_training.iv_floor_enforcer import IVFloorEnforcer
from src.ml_training.static_macro_injector import StaticMacroInjector
from src.ml_training.feature_matrix_validator import FeatureMatrixValidator
from src.ml_training.infrastructure.progress_store import ETLProgressStore
from src.ml_training.infrastructure.degradation_store import DegradationEventStore
from src.ml_training.models.rolling_etl_models import RollingETLConfig, FetchStatus
from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)


async def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "2019-06"
    end = sys.argv[2] if len(sys.argv) > 2 else "2026-06"

    data_dir = os.path.join(tempfile.gettempdir(), "avv_etl_raw_v2")
    os.makedirs(data_dir, exist_ok=True)

    config = RollingETLConfig(
        start_month=start, end_month=end,
        raw_data_dir=data_dir,
        parquet_path=os.path.join(os.getcwd(), "avv_features.parquet"),
        progress_file=os.path.join(os.getcwd(), "etl_progress.json"),
        degradation_file=os.path.join(os.getcwd(), "degradation_events.json"),
        n_workers=14,
        macro_data_dir=os.path.join(os.getcwd(), "data", "historical", "macro"),
        iv_floor_low=0.05,
        iv_floor_high=5.0,
        join_asof_tolerance="1d",
        health_check_enabled=True,
    )

    print("=" * 60)
    print("RollingETLPipeline v2 (Remediated)")
    print("=" * 60)
    print(f"  Range: {start} -> {end}")
    print(f"  Data dir: {data_dir}")
    print(f"  Macro dir: {config.macro_data_dir}")
    print(f"  IV Floor: [{config.iv_floor_low}, {config.iv_floor_high}]")
    print(f"  Health Check: {config.health_check_enabled}")

    print(f"\n[1/4] Generating synthetic data...")
    t0 = time.time()
    gen = SyntheticDataGenerator(seed=42)
    gen.generate_all_months(start, end, data_dir)
    print(f"  Done in {time.time()-t0:.1f}s")

    print(f"\n[2/4] Prechecking macro CSV files...")
    macro_injector = StaticMacroInjector(
        macro_dir=config.macro_data_dir,
        join_asof_tolerance=config.join_asof_tolerance,
    )
    try:
        macro_injector.precheck()
        print("  All 4 CSV files present")
    except FileNotFoundError as e:
        print(f"  FATAL: {e}")
        sys.exit(1)

    iv_enforcer = IVFloorEnforcer(
        iv_floor_low=config.iv_floor_low,
        iv_floor_high=config.iv_floor_high,
    )
    validator = FeatureMatrixValidator()

    processor = MultiCoreProcessor(config, iv_floor_enforcer=iv_enforcer)
    appender = FeatureAppender(
        config=config,
        static_macro_injector=macro_injector,
        feature_matrix_validator=validator,
    )

    progress_store = ETLProgressStore(config.progress_file)
    from src.ml_training.rolling_etl import RollingETLPipeline
    all_months = RollingETLPipeline._generate_month_range(start, end)
    completed = progress_store.get_completed_months()
    pending = [m for m in all_months if m not in completed]

    print(f"\n[3/4] Processing {len(pending)} months...")
    print(f"  Total: {len(all_months)}, Completed: {len(completed)}, Pending: {len(pending)}")

    success_count = 0
    fail_count = 0
    t_start = time.time()

    for i, month in enumerate(pending):
        local_path = os.path.join(data_dir, f"{month}.csv.gz")
        if not os.path.exists(local_path):
            print(f"  [{i+1}/{len(pending)}] {month}: SKIP (no data file)")
            progress_store.record_month_failure(month)
            fail_count += 1
            continue

        try:
            t0 = time.time()
            features = processor.process_monthly_data(month, local_path)
            proc_time = time.time() - t0

            append_result = await appender.append_features(month, features)
            if append_result.success:
                if os.path.exists(local_path):
                    os.remove(local_path)
                progress_store.record_month_success(month)
                success_count += 1
                status = "OK"
            else:
                progress_store.record_month_failure(month)
                fail_count += 1
                status = "APPEND_FAIL"

            elapsed = time.time() - t0
            print(f"  [{i+1}/{len(pending)}] {month}: {status} | {len(features.dates)}d | {elapsed:.1f}s | proc={proc_time:.1f}s")

        except Exception as e:
            progress_store.record_month_failure(month)
            fail_count += 1
            print(f"  [{i+1}/{len(pending)}] {month}: ERROR - {e}")

    total_time = time.time() - t_start
    print(f"\n[4/4] Complete in {total_time:.1f}s")
    print(f"  Success: {success_count}, Failed: {fail_count}")

    if os.path.exists(config.parquet_path):
        import polars as pl
        df = pl.read_parquet(config.parquet_path)
        print(f"\n=== Final Result ===")
        print(f"  Total rows: {df.height}")
        print(f"  Columns: {df.columns}")
        print(f"  Date range: {df['date'].min()} -> {df['date'].max()}")

        for col in df.columns:
            if col == "date":
                continue
            series = df[col].drop_nulls()
            if len(series) > 0 and series.dtype in (pl.Float64, pl.Float32, pl.Int64, pl.Int32):
                var = float(series.var()) if len(series) > 1 else 0.0
                all_zero = float(series.sum()) == 0.0 if col in ("funding_rate", "oi") else False
                print(f"  {col}: min={float(series.min()):.4f}, max={float(series.max()):.4f}, var={var:.6f}, all_zero={all_zero}")


if __name__ == "__main__":
    asyncio.run(main())
