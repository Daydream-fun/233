import math
from typing import Dict, List, Optional, Tuple

import polars as pl
import numpy as np

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rolling_etl_models import (
    ColumnStats, HealthCheckReport, PHYSICAL_RANGES,
)

logger = setup_logger(__name__)


class FeatureMatrixValidator:
    def __init__(self, physical_ranges: Optional[Dict[str, Tuple[float, float]]] = None):
        self._physical_ranges = physical_ranges or PHYSICAL_RANGES

    def validate_feature_matrix(self, df: pl.DataFrame) -> HealthCheckReport:
        if df.height == 0:
            raise ValueError("Feature matrix is empty (0 rows)")

        failed_assertions: List[str] = []

        try:
            self._assert_no_constant_columns(df)
        except ValueError as e:
            failed_assertions.append(str(e))

        try:
            self._assert_no_all_zero_columns(df)
        except ValueError as e:
            failed_assertions.append(str(e))

        null_ratios = self._compute_null_ratios(df)
        extreme_warnings = self._check_extreme_values(df)

        column_stats = self._build_column_stats(df, null_ratios, extreme_warnings)

        passed = len(failed_assertions) == 0
        report = HealthCheckReport(
            total_rows=df.height,
            total_columns=df.width,
            column_stats=tuple(column_stats),
            passed=passed,
            failed_assertions=tuple(failed_assertions),
        )

        logger.info("health_check_report",
                     passed=passed,
                     total_rows=report.total_rows,
                     total_columns=report.total_columns,
                     failed_assertions=failed_assertions,
                     column_summaries=[(cs.column_name, cs.null_ratio, cs.is_constant, cs.is_all_zero) for cs in column_stats])

        if not passed:
            raise ValueError(f"Health check failed: {failed_assertions}")

        return report

    def _assert_no_constant_columns(self, df: pl.DataFrame) -> None:
        for col in df.columns:
            if df[col].dtype in (pl.Utf8, pl.Boolean, pl.Date, pl.Datetime):
                continue
            series = df[col].drop_nulls()
            if len(series) == 0:
                continue
            variance = float(series.var())
            if variance is not None and variance == 0.0:
                raise ValueError(f"Constant column detected: '{col}' has zero variance")

    def _assert_no_all_zero_columns(self, df: pl.DataFrame) -> None:
        zero_check_cols = ["funding_rate", "oi"]
        for col in zero_check_cols:
            if col not in df.columns:
                continue
            series = df[col].drop_nulls()
            if len(series) == 0:
                raise ValueError(f"Column '{col}' has no non-null values")
            if float(series.sum()) == 0.0:
                raise ValueError(f"Column '{col}' is all zeros")

    def _compute_null_ratios(self, df: pl.DataFrame) -> Dict[str, float]:
        ratios = {}
        total = df.height
        if total == 0:
            return ratios
        for col in df.columns:
            null_count = df[col].null_count()
            ratios[col] = null_count / total
        return ratios

    def _check_extreme_values(self, df: pl.DataFrame) -> Dict[str, List[str]]:
        warnings: Dict[str, List[str]] = {}
        for col in df.columns:
            if col not in self._physical_ranges:
                continue
            if df[col].dtype in (pl.Utf8, pl.Boolean, pl.Date, pl.Datetime):
                continue
            low, high = self._physical_ranges[col]
            series = df[col].drop_nulls()
            if len(series) == 0:
                continue
            col_warnings = []
            min_val = float(series.min())
            max_val = float(series.max())
            if min_val < low:
                col_warnings.append(f"{col} min={min_val:.6f} below floor={low}")
            if max_val > high:
                col_warnings.append(f"{col} max={max_val:.6f} above ceiling={high}")
            if col_warnings:
                warnings[col] = col_warnings
                for w in col_warnings:
                    logger.warn("extreme_value_detected", warning=w)
        return warnings

    def _build_column_stats(self, df: pl.DataFrame, null_ratios: Dict[str, float],
                            extreme_warnings: Dict[str, List[str]]) -> List[ColumnStats]:
        stats = []
        for col in df.columns:
            if df[col].dtype in (pl.Utf8, pl.Boolean, pl.Date, pl.Datetime):
                stats.append(ColumnStats(
                    column_name=col,
                    null_ratio=null_ratios.get(col, 0.0),
                    min_value=None,
                    max_value=None,
                    variance=None,
                    is_constant=False,
                    is_all_zero=False,
                    extreme_value_warnings=tuple(extreme_warnings.get(col, [])),
                ))
                continue

            series = df[col].drop_nulls()
            min_val = float(series.min()) if len(series) > 0 else None
            max_val = float(series.max()) if len(series) > 0 else None
            variance = float(series.var()) if len(series) > 1 else None
            is_constant = variance is not None and variance == 0.0
            is_all_zero = len(series) > 0 and float(series.sum()) == 0.0

            stats.append(ColumnStats(
                column_name=col,
                null_ratio=null_ratios.get(col, 0.0),
                min_value=min_val,
                max_value=max_val,
                variance=variance,
                is_constant=is_constant,
                is_all_zero=is_all_zero,
                extreme_value_warnings=tuple(extreme_warnings.get(col, [])),
            ))
        return stats