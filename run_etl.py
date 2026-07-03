import asyncio
import os
import sys
import tempfile

from src.ml_training.rolling_etl import RollingETLPipeline
from src.ml_training.models.rolling_etl_models import RollingETLConfig


async def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "2024-06"
    end = sys.argv[2] if len(sys.argv) > 2 else start

    data_dir = os.path.join(tempfile.gettempdir(), "avv_etl_raw")
    os.makedirs(data_dir, exist_ok=True)

    config = RollingETLConfig(
        start_month=start,
        end_month=end,
        raw_data_dir=data_dir,
        parquet_path=os.path.join(os.getcwd(), "avv_features.parquet"),
        progress_file=os.path.join(os.getcwd(), "etl_progress.json"),
        degradation_file=os.path.join(os.getcwd(), "degradation_events.json"),
        n_workers=14,
    )

    print(f"=== RollingETLPipeline ===")
    print(f"  Range: {start} -> {end}")
    print(f"  Raw dir: {data_dir}")
    print(f"  Parquet: {config.parquet_path}")
    print(f"  Mode: Deribit API v2")
    print()

    pipeline = RollingETLPipeline(config=config, use_api=True)
    await pipeline.run_monthly_iteration()

    if os.path.exists(config.parquet_path):
        import polars as pl
        df = pl.read_parquet(config.parquet_path)
        print(f"\n=== Result ===")
        print(f"  Rows: {df.height}")
        print(f"  Cols: {df.columns}")
        print(f"  Preview:\n{df.head(10)}")


if __name__ == "__main__":
    asyncio.run(main())