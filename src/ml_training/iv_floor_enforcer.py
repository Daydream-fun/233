import math
from typing import List, Optional, Tuple

import numpy as np
import polars as pl

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.data_models import IVResult
from src.ml_training.models.rolling_etl_models import IVFloorEnforcementLog

logger = setup_logger(__name__)


class IVFloorEnforcer:
    def __init__(self, iv_floor_low: float = 0.05, iv_floor_high: float = 5.0):
        self._iv_floor_low = iv_floor_low
        self._iv_floor_high = iv_floor_high

    def enforce(self, iv_results: List[IVResult]) -> List[IVResult]:
        if not iv_results:
            return iv_results

        df = self._to_dataframe(iv_results)
        df = df.sort(["strike", "timestamp"])

        is_invalid = (
            (pl.col("iv") < self._iv_floor_low)
            | (pl.col("iv") > self._iv_floor_high)
            | pl.col("iv").is_null()
            | (pl.col("iv") == 0.0)
        )

        df = df.with_columns(
            pl.when(is_invalid)
            .then(None)
            .otherwise(pl.col("iv"))
            .alias("iv_original")
        )

        df = df.with_columns(
            pl.col("iv_original")
            .forward_fill()
            .over("strike")
            .alias("iv_filled")
        )

        enforcement_logs: List[IVFloorEnforcementLog] = []
        invalid_mask_rows = df.filter(is_invalid)
        for row in invalid_mask_rows.iter_rows(named=True):
            original_iv = row.get("iv")
            filled_iv = row.get("iv_filled")
            reason = self._classify_reason(original_iv)
            enforcement_logs.append(IVFloorEnforcementLog(
                strike=row["strike"],
                timestamp=row["timestamp"],
                original_iv=original_iv if original_iv is not None and not math.isnan(original_iv) else None,
                filled_iv=filled_iv if filled_iv is not None and not math.isnan(filled_iv) else None,
                reason=reason,
            ))
            logger.warn("iv_intercepted", strike=row["strike"], timestamp=row["timestamp"],
                         original_iv=original_iv, filled_iv=filled_iv, reason=reason)

        df = df.with_columns(
            pl.when(is_invalid)
            .then(pl.col("iv_filled"))
            .otherwise(pl.col("iv"))
            .alias("iv")
        )

        df = df.drop(["iv_original", "iv_filled"])

        return self._from_dataframe(df)

    def _to_dataframe(self, iv_results: List[IVResult]) -> pl.DataFrame:
        data = {
            "instrument_name": [r.instrument_name for r in iv_results],
            "timestamp": [r.timestamp for r in iv_results],
            "strike": [self._extract_strike(r.instrument_name) for r in iv_results],
            "iv": [r.iv if not math.isnan(r.iv) else None for r in iv_results],
            "delta": [r.delta for r in iv_results],
            "dte": [r.dte for r in iv_results],
            "option_type": [r.option_type for r in iv_results],
        }
        return pl.DataFrame(data)

    def _from_dataframe(self, df: pl.DataFrame) -> List[IVResult]:
        results = []
        for row in df.iter_rows(named=True):
            iv_val = row["iv"]
            if iv_val is not None and math.isnan(iv_val):
                iv_val = float("nan")
            results.append(IVResult(
                instrument_name=row["instrument_name"],
                timestamp=row["timestamp"],
                iv=iv_val if iv_val is not None else float("nan"),
                delta=row["delta"],
                dte=row["dte"],
                option_type=row["option_type"],
            ))
        return results

    @staticmethod
    def _extract_strike(instrument_name: str) -> float:
        parts = instrument_name.split("-")
        for part in reversed(parts):
            try:
                return float(part)
            except ValueError:
                continue
        return 0.0

    def _classify_reason(self, iv: Optional[float]) -> str:
        if iv is None or (isinstance(iv, float) and math.isnan(iv)):
            return "is_nan"
        if iv == 0.0:
            return "is_zero"
        if iv < self._iv_floor_low:
            return "below_floor"
        if iv > self._iv_floor_high:
            return "above_ceiling"
        return "unknown"