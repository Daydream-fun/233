import os
from typing import Optional

import polars as pl

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rolling_etl_models import (
    MonthlyFeatureMatrix, MacroCSVSpec, REQUIRED_MACRO_FILES,
)

logger = setup_logger(__name__)


class StaticMacroInjector:
    def __init__(self, macro_dir: str = "data/historical/macro", join_asof_tolerance: str = "1d"):
        self._macro_dir = macro_dir
        self._join_asof_tolerance = join_asof_tolerance
        self._csv_cache: dict = {}

    def precheck(self) -> None:
        missing = []
        for spec in REQUIRED_MACRO_FILES:
            path = os.path.join(self._macro_dir, spec.filename)
            if not os.path.isfile(path):
                missing.append(path)
        if missing:
            raise FileNotFoundError(
                "Missing required macro CSV files: " + ", ".join(missing)
            )

    def inject(self, monthly_features: MonthlyFeatureMatrix) -> pl.DataFrame:
        option_df = self._build_option_df(monthly_features)

        for spec in REQUIRED_MACRO_FILES:
            macro_df = self._load_csv(spec.filename, spec.value_columns, spec.date_column)
            option_df = self._join_asof_macro(option_df, macro_df)

        macro_col_names = []
        for spec in REQUIRED_MACRO_FILES:
            macro_col_names.extend(spec.value_columns)

        for col in macro_col_names:
            if col in option_df.columns:
                option_df = option_df.with_columns(
                    pl.col(col).forward_fill().alias(col)
                )

        logger.info("macro_injection_complete", n_rows=option_df.height,
                     n_cols=option_df.width, macro_columns=macro_col_names)
        return option_df

    def _build_option_df(self, monthly_features: MonthlyFeatureMatrix) -> pl.DataFrame:
        return pl.DataFrame({
            "date": list(monthly_features.dates),
            "30D_ATM_IV": list(monthly_features.thirty_d_atm_iv),
            "25_Delta_Skew": list(monthly_features.twenty_five_delta_skew),
            "25_Delta_Skew_interpolated": list(monthly_features.twenty_five_delta_skew_interpolated),
        }).with_columns(
            pl.col("date").str.strptime(pl.Date, "%Y-%m-%d").alias("date")
        ).sort("date")

    def _load_csv(self, filename: str, value_columns: tuple, date_column: str) -> pl.DataFrame:
        if filename in self._csv_cache:
            return self._csv_cache[filename]

        path = os.path.join(self._macro_dir, filename)
        df = pl.read_csv(path)
        if date_column not in df.columns:
            raise ValueError(f"CSV {filename} missing date column '{date_column}'")

        df = df.with_columns(
            pl.col(date_column).str.strptime(pl.Date, "%Y-%m-%d").alias(date_column)
        ).sort(date_column)

        self._csv_cache[filename] = df
        return df

    def _join_asof_macro(self, option_df: pl.DataFrame, macro_df: pl.DataFrame) -> pl.DataFrame:
        macro_date_col = None
        for spec in REQUIRED_MACRO_FILES:
            if any(col in macro_df.columns for col in spec.value_columns):
                macro_date_col = spec.date_column
                break
        if macro_date_col is None:
            macro_date_col = "date"

        if macro_date_col not in macro_df.columns:
            macro_date_col = macro_df.columns[0]

        join_cols = [c for c in macro_df.columns if c != macro_date_col]

        result = option_df.join_asof(
            macro_df,
            on=macro_date_col if macro_date_col == "date" else macro_date_col,
            strategy="backward",
            tolerance=self._join_asof_tolerance,
        )

        if macro_date_col != "date" and macro_date_col in result.columns:
            dup_count = result.columns.count(macro_date_col)
            if dup_count > 1:
                result = result.drop(macro_date_col)

        return result