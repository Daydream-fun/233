import os
import gzip
import json
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor

import polars as pl
import psutil

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.data_models import DeribitOptionTick

logger = setup_logger(__name__)

_MEMORY_WARN_GB = 28
_FILE_SIZE_LAZY_GB = 1.0


class DeribitArchiveReader:
    def __init__(self, max_workers: int = 14, memory_warn_gb: float = _MEMORY_WARN_GB):
        self._max_workers = max_workers
        self._memory_warn_gb = memory_warn_gb

    def _check_memory(self):
        usage_gb = psutil.Process().memory_info().rss / (1024 ** 3)
        if usage_gb > self._memory_warn_gb:
            logger.warn("memory_high", usage_gb=usage_gb, threshold_gb=self._memory_warn_gb)

    def load_archive(self, data_dir: str) -> pl.DataFrame:
        files = self._discover_files(data_dir)
        if not files:
            logger.warn("no_archive_files", data_dir=data_dir)
            return pl.DataFrame()
        files.sort(key=lambda f: os.path.getsize(f), reverse=True)
        results = []
        with ThreadPoolExecutor(max_workers=self._max_workers) as executor:
            futures = {executor.submit(self._load_single_file, f): f for f in files}
            for future in futures:
                filepath = futures[future]
                try:
                    df = future.result()
                    if df is not None and len(df) > 0:
                        results.append(df)
                except Exception as e:
                    logger.error("file_load_failed", filepath=filepath, error=str(e))
        if not results:
            return pl.DataFrame()
        combined = pl.concat(results, how="diagonal")
        self._check_memory()
        return combined

    def _discover_files(self, data_dir: str) -> List[str]:
        found = []
        for root, _, filenames in os.walk(data_dir):
            for fn in filenames:
                if fn.endswith(".csv.gz") or fn.endswith(".json.gz") or fn.endswith(".csv"):
                    found.append(os.path.join(root, fn))
        return found

    def _load_single_file(self, filepath: str) -> Optional[pl.DataFrame]:
        file_size_gb = os.path.getsize(filepath) / (1024 ** 3)
        try:
            if filepath.endswith(".csv.gz"):
                if file_size_gb > _FILE_SIZE_LAZY_GB:
                    lf = pl.scan_csv(filepath, infer_schema_length=10000)
                    df = lf.collect()
                else:
                    df = pl.read_csv(filepath)
                return df
            elif filepath.endswith(".csv"):
                if file_size_gb > _FILE_SIZE_LAZY_GB:
                    lf = pl.scan_csv(filepath, infer_schema_length=10000)
                    df = lf.collect()
                else:
                    df = pl.read_csv(filepath)
                return df
            elif filepath.endswith(".json.gz"):
                with gzip.open(filepath, "rt", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    df = pl.DataFrame(data)
                else:
                    df = pl.DataFrame([data])
                return df
        except Exception as e:
            logger.error("file_parse_failed", filepath=filepath, error=str(e))
            return None

    @staticmethod
    def parse_instrument_name(instrument_name: str) -> Dict[str, Any]:
        parts = instrument_name.split("-")
        if len(parts) >= 4:
            underlying = parts[0]
            expiry = parts[1]
            strike = float(parts[2]) if parts[2].replace(".", "").isdigit() else 0.0
            option_type = "put" if parts[-1].upper() == "P" else "call"
            return {"underlying": underlying, "expiry": expiry, "strike": strike, "option_type": option_type}
        return {"underlying": "", "expiry": "", "strike": 0.0, "option_type": "put"}