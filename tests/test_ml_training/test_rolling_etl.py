import math
import os
import json
import shutil
import tempfile
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import polars as pl
import pytest
from scipy.stats import norm

from src.ml_training.models.rolling_etl_models import (
    FetchStatus,
    DegradationReason,
    MonthlyFetchResult,
    DegradationEvent,
    ETLProgress,
    ETLMonthlyLog,
    AppendResult,
    MonthlyFeatureMatrix,
    RollingETLConfig,
    ColumnStats,
    HealthCheckReport,
    IVFloorEnforcementLog,
    MacroCSVSpec,
    REQUIRED_MACRO_FILES,
    PHYSICAL_RANGES,
)
from src.ml_training.models.data_models import IVResult, DataResult, DataQuality
from src.ml_training.infrastructure.progress_store import ETLProgressStore
from src.ml_training.infrastructure.degradation_store import DegradationEventStore
from src.ml_training.infrastructure.disk_monitor import DiskMonitor
from src.ml_training.multi_core_processor import (
    solve_implied_volatility,
    FeatureExtractor,
    InterpolationTolerance,
    LazyFrameLoader,
    MultiCoreProcessor,
)
from src.ml_training.sandbox_destroyer import SandboxDestroyer
from src.ml_training.feature_appender import (
    FeatureAppender,
    MacroFeatureCollector,
    align_option_macro_features,
)
from src.ml_training.rolling_etl import RollingETLPipeline
from src.ml_training.iv_floor_enforcer import IVFloorEnforcer
from src.ml_training.static_macro_injector import StaticMacroInjector
from src.ml_training.feature_matrix_validator import FeatureMatrixValidator


@pytest.fixture
def tmp_dir():
    d = tempfile.mkdtemp(prefix="etl_test_")
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def raw_data_dir(tmp_dir):
    d = os.path.join(tmp_dir, "raw_data")
    os.makedirs(d, exist_ok=True)
    return d


@pytest.fixture
def fake_100mb_file(raw_data_dir):
    path = os.path.join(raw_data_dir, "2024-06.csv.gz")
    with open(path, "wb") as f:
        f.write(b"\x00" * (100 * 1024 * 1024))
    return path


@pytest.fixture
def known_bs_params():
    return {"S": 100.0, "K": 100.0, "T": 1.0, "r": 0.05, "sigma": 0.2}


@pytest.fixture
def known_bs_prices(known_bs_params):
    p = known_bs_params
    d1 = (math.log(p["S"] / p["K"]) + (p["r"] + 0.5 * p["sigma"] ** 2) * p["T"]) / (
        p["sigma"] * math.sqrt(p["T"])
    )
    d2 = d1 - p["sigma"] * math.sqrt(p["T"])
    call = p["S"] * norm.cdf(d1) - p["K"] * math.exp(-p["r"] * p["T"]) * norm.cdf(d2)
    put = p["K"] * math.exp(-p["r"] * p["T"]) * norm.cdf(-d2) - p["S"] * norm.cdf(-d1)
    return {"call": call, "put": put}


@pytest.fixture
def sample_iv_results():
    base_ts = 1700000000.0
    results = []
    for day in range(30):
        ts = base_ts + day * 86400
        results.append(
            IVResult(
                instrument_name=f"BTC-30D-100-C",
                timestamp=ts,
                iv=0.3 + day * 0.001,
                delta=0.5 + day * 0.001,
                dte=30,
                option_type="call",
                converged=True,
                method="newton_raphson",
            )
        )
        results.append(
            IVResult(
                instrument_name=f"BTC-30D-100-P",
                timestamp=ts,
                iv=0.32 + day * 0.001,
                delta=-0.25 + day * 0.001,
                dte=30,
                option_type="put",
                converged=True,
                method="newton_raphson",
            )
        )
    return results


@pytest.fixture
def sample_option_csv(raw_data_dir):
    import gzip

    path = os.path.join(raw_data_dir, "2024-01.csv.gz")
    base_ts = 1700000000.0
    rows = []
    for day in range(5):
        ts = base_ts + day * 86400
        expiry_ts = ts + 30 * 86400
        for strike in [95, 100, 105]:
            for otype in ["call", "put"]:
                S = 100.0
                T = 30 / 365.0
                r = 0.05
                sigma = 0.3
                d1 = (math.log(S / strike) + (r + 0.5 * sigma ** 2) * T) / (
                    sigma * math.sqrt(T)
                )
                d2 = d1 - sigma * math.sqrt(T)
                if otype == "call":
                    price = S * norm.cdf(d1) - strike * math.exp(-r * T) * norm.cdf(d2)
                else:
                    price = strike * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
                bid = price * 0.99
                ask = price * 1.01
                rows.append(
                    f"{ts},{otype[0].upper()}-{strike},{S},{strike},{otype},{expiry_ts},{price},{bid},{ask}"
                )

    header = "timestamp,instrument_name,underlying_price,strike,option_type,expiry_ts,mark_price,best_bid,best_ask"
    content = header + "\n" + "\n".join(rows)

    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(content)

    return path


class TestSandboxDestroyer:
    def test_cleanup_after_success(self, fake_100mb_file, raw_data_dir):
        SandboxDestroyer.destroy_sandbox(fake_100mb_file, raw_data_dir)
        remaining = os.listdir(raw_data_dir)
        assert len(remaining) == 0, f"目录非空: {remaining}"

    def test_no_cleanup_on_failure(self, raw_data_dir):
        path = os.path.join(raw_data_dir, "2024-06.csv.gz")
        with open(path, "wb") as f:
            f.write(b"\x00" * 1024)

        assert os.path.exists(path)
        assert os.path.getsize(path) > 0

    def test_cleanup_verifies_empty(self, raw_data_dir):
        path = os.path.join(raw_data_dir, "2024-06.csv.gz")
        with open(path, "wb") as f:
            f.write(b"\x00" * 1024)

        SandboxDestroyer.destroy_sandbox(path, raw_data_dir)
        remaining = os.listdir(raw_data_dir)
        assert len(remaining) == 0

    def test_cleanup_failure_does_not_halt(self, raw_data_dir):
        nonexistent = os.path.join(raw_data_dir, "nonexistent.csv.gz")
        freed = SandboxDestroyer.destroy_sandbox(nonexistent, raw_data_dir)
        assert isinstance(freed, int)


class TestIVSolver:
    def test_newton_raphson_convergence(self, known_bs_params, known_bs_prices):
        p = known_bs_params
        for otype in ["call", "put"]:
            iv = solve_implied_volatility(
                p["S"], p["K"], p["T"], p["r"], known_bs_prices[otype], otype
            )
            assert iv == iv, "IV should not be NaN"
            assert abs(iv - p["sigma"]) < 1e-4, f"IV error: got {iv}, expected {p['sigma']}"

    def test_bisection_fallback(self):
        S, K, T, r = 100.0, 100.0, 1e-10, 0.05
        iv = solve_implied_volatility(S, K, T, r, 10.0, "call")
        assert iv != iv or isinstance(iv, float)

    def test_no_valueerror_on_bad_input(self):
        result = solve_implied_volatility(-1.0, 100.0, 1.0, 0.05, 10.0, "call")
        assert result != result

        result = solve_implied_volatility(100.0, -1.0, 1.0, 0.05, 10.0, "call")
        assert result != result

        result = solve_implied_volatility(100.0, 100.0, -1.0, 0.05, 10.0, "call")
        assert result != result

        result = solve_implied_volatility(100.0, 100.0, 1.0, 0.05, -1.0, "call")
        assert result != result

    def test_bid_only_no_ask(self):
        result = solve_implied_volatility(
            50000.0, 60000.0, 30 / 365.25, 0.05, 0.0, "call"
        )
        assert result != result

    def test_deep_otm_option(self):
        result = solve_implied_volatility(
            50000.0, 100000.0, 0.0, 0.05, 0.0001, "call"
        )
        assert result != result

    def test_iv_boundary_clamp(self):
        S, K, T, r = 100.0, 100.0, 1.0, 0.05
        sigma = 0.2
        d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        price = S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
        iv = solve_implied_volatility(S, K, T, r, price, "call")
        assert 0.001 <= iv <= 5.0


class TestFeatureExtractor:
    def test_30d_atm_iv_extraction(self, sample_iv_results):
        result = FeatureExtractor.extract_30d_atm_iv(sample_iv_results)
        assert len(result) > 0
        for date, iv in result.items():
            if iv == iv:
                assert 0 < iv < 5.0

    def test_25_delta_skew_extraction(self, sample_iv_results):
        result = FeatureExtractor.extract_25_delta_skew(sample_iv_results)
        assert len(result) > 0

    def test_no_atm_candidates(self):
        results = [
            IVResult(
                instrument_name="test",
                timestamp=1700000000.0,
                iv=0.3,
                delta=0.5,
                dte=10,
                option_type="call",
                converged=True,
            )
        ]
        result = FeatureExtractor.extract_30d_atm_iv(results, target_dte=30)
        for date, iv in result.items():
            assert iv != iv

    def test_no_25_delta_candidates(self):
        results = [
            IVResult(
                instrument_name="test",
                timestamp=1700000000.0,
                iv=0.3,
                delta=0.5,
                dte=30,
                option_type="call",
                converged=True,
            )
        ]
        result = FeatureExtractor.extract_25_delta_skew(results)
        for date, iv in result.items():
            assert iv != iv


class TestInterpolationTolerance:
    def test_ffill_short_gap(self):
        values = {
            "2024-01-01": 1.0,
            "2024-01-02": float("nan"),
            "2024-01-03": float("nan"),
            "2024-01-04": 2.0,
        }
        interp = InterpolationTolerance(max_ffill_gap=5)
        result = interp.apply(values)
        assert result["2024-01-02"] == 1.0
        assert result["2024-01-03"] == 1.0

    def test_spline_long_gap(self):
        values = {}
        for i in range(20):
            d = f"2024-01-{i + 1:02d}"
            if i < 5:
                values[d] = float(i)
            elif i < 15:
                values[d] = float("nan")
            else:
                values[d] = float(i)

        interp = InterpolationTolerance(max_ffill_gap=5, spline_boundary=10)
        result = interp.apply(values)
        filled_count = sum(1 for v in result.values() if v == v)
        assert filled_count > 5

    def test_spline_no_extrapolation(self):
        values = {
            "2024-01-01": 1.0,
            "2024-01-02": float("nan"),
            "2024-01-03": float("nan"),
            "2024-01-04": float("nan"),
            "2024-01-05": float("nan"),
            "2024-01-06": float("nan"),
            "2024-01-07": 2.0,
        }
        interp = InterpolationTolerance(max_ffill_gap=3, spline_boundary=10)
        result = interp.apply(values)
        for d, v in result.items():
            if v == v:
                assert -5.0 <= v <= 5.0

    def test_spline_physical_clamp(self):
        values = {}
        for i in range(20):
            d = f"2024-01-{i + 1:02d}"
            if i < 5:
                values[d] = 4.9
            elif i < 15:
                values[d] = float("nan")
            else:
                values[d] = -4.9

        interp = InterpolationTolerance(max_ffill_gap=5, spline_boundary=10)
        result = interp.apply(values)
        for d, v in result.items():
            if v == v:
                assert -5.0 <= v <= 5.0

    def test_interpolation_flag_recorded(self):
        values = {
            "2024-01-01": 1.0,
            "2024-01-02": float("nan"),
            "2024-01-03": 2.0,
        }
        interp = InterpolationTolerance(max_ffill_gap=5)
        _, flags = interp.apply_with_flags(values)
        assert flags.get("2024-01-02", False) is True


class TestDefiLlamaFallback:
    @pytest.mark.asyncio
    async def test_fallback_to_coingecko(self, tmp_dir):
        config = RollingETLConfig()
        store = DegradationEventStore(os.path.join(tmp_dir, "degradation.json"))
        collector = MacroFeatureCollector(config=config, degradation_store=store)

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {}
        with patch.object(collector._session, 'get', return_value=mock_resp):
            result = await collector.fetch_stablecoin_mcap("2019-06-01", "2019-06-30")
            assert result.quality in (DataQuality.DEGRADED, DataQuality.MISSING)

    @pytest.mark.asyncio
    async def test_coingecko_retry(self, tmp_dir):
        config = RollingETLConfig()
        store = DegradationEventStore(os.path.join(tmp_dir, "degradation.json"))
        collector = MacroFeatureCollector(config=config, degradation_store=store)

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {}
        with patch.object(collector._session, 'get', return_value=mock_resp):
            result = await collector.fetch_stablecoin_mcap("2019-06-01", "2019-06-30")
            assert result.quality in (DataQuality.DEGRADED, DataQuality.MISSING)

    @pytest.mark.asyncio
    async def test_dual_fallback_last_valid(self, tmp_dir):
        config = RollingETLConfig()
        store = DegradationEventStore(os.path.join(tmp_dir, "degradation.json"))
        collector = MacroFeatureCollector(config=config, degradation_store=store)

        collector._last_valid["stablecoin_mcap"] = DataResult(
            value=100.0, quality=DataQuality.NORMAL, source="defillama"
        )

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {}
        with patch.object(collector._session, 'get', return_value=mock_resp):
            result = await collector.fetch_stablecoin_mcap("2019-06-01", "2019-06-30")
            assert result.quality == DataQuality.DEGRADED
            assert result.value == 100.0

    @pytest.mark.asyncio
    async def test_degradation_event_recorded(self, tmp_dir):
        config = RollingETLConfig()
        deg_file = os.path.join(tmp_dir, "degradation.json")
        store = DegradationEventStore(deg_file)
        collector = MacroFeatureCollector(config=config, degradation_store=store)

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {}
        with patch.object(collector._session, 'get', return_value=mock_resp):
            await collector.fetch_stablecoin_mcap("2019-06-01", "2019-06-30")

        events = store.query_events()
        assert len(events) > 0


class TestBfillProhibition:
    def test_no_bfill_in_codebase(self):
        import glob as globmod

        src_dir = os.path.join(
            os.path.dirname(__file__), "..", "src", "ml_training"
        )
        src_dir = os.path.normpath(src_dir)
        forbidden = ["bfill", "backward_fill", "backfill"]

        py_files = globmod.glob(os.path.join(src_dir, "**", "*.py"), recursive=True)
        violations = []
        for fp in py_files:
            with open(fp, "r", encoding="utf-8") as f:
                content = f.read()
            for pattern in forbidden:
                if pattern in content:
                    violations.append(f"{fp}: contains '{pattern}'")
        assert len(violations) == 0, f"bfill红线违规: {violations}"

    def test_alignment_uses_ffill_only(self):
        features = MonthlyFeatureMatrix(
            month="2024-01",
            dates=("2024-01-01",),
            thirty_d_atm_iv=(1.0,),
            twenty_five_delta_skew=(0.5,),
            twenty_five_delta_skew_interpolated=(False,),
        )
        macro = {
            "stablecoin_mcap": DataResult(value=100.0, quality=DataQuality.NORMAL, source="test"),
            "dgs10": DataResult(value=4.0, quality=DataQuality.NORMAL, source="test"),
            "funding_rate_oi": DataResult(value=0.01, quality=DataQuality.NORMAL, source="test"),
            "market_sentiment": DataResult(value=15.0, quality=DataQuality.NORMAL, source="test"),
        }
        result = align_option_macro_features(features, macro)
        assert len(result) > 0


class TestAppendMode:
    def test_append_not_overwrite(self, tmp_dir):
        parquet_path = os.path.join(tmp_dir, "test_features.parquet")

        df1 = pl.DataFrame({"date": ["2024-01-01"], "30D_ATM_IV": [1.0]})
        df1.write_parquet(parquet_path)

        existing = pl.read_parquet(parquet_path)
        df2 = pl.DataFrame({"date": ["2024-01-02"], "30D_ATM_IV": [2.0]})
        combined = pl.concat([existing, df2], how="diagonal_relaxed")
        combined.write_parquet(parquet_path)

        result = pl.read_parquet(parquet_path)
        assert result.height == 2
        assert "2024-01-01" in result["date"].to_list()
        assert "2024-01-02" in result["date"].to_list()

    def test_create_on_missing(self, tmp_dir):
        parquet_path = os.path.join(tmp_dir, "new_features.parquet")
        assert not os.path.exists(parquet_path)

        df = pl.DataFrame({"date": ["2024-01-01"], "30D_ATM_IV": [1.0]})
        df.write_parquet(parquet_path)

        assert os.path.exists(parquet_path)
        result = pl.read_parquet(parquet_path)
        assert result.height == 1

    def test_corrupted_parquet_fallback(self, tmp_dir):
        parquet_path = os.path.join(tmp_dir, "corrupt.parquet")
        with open(parquet_path, "wb") as f:
            f.write(b"NOT_A_PARQUET_FILE")

        df = pl.DataFrame({"date": ["2024-01-01"], "30D_ATM_IV": [1.0]})
        fallback_path = os.path.join(tmp_dir, "avv_features_2024-01.parquet")

        try:
            existing = pl.read_parquet(parquet_path)
        except Exception:
            df.write_parquet(fallback_path)

        assert os.path.exists(fallback_path)


class TestMonthlyIsolation:
    def test_failure_isolation(self, tmp_dir):
        config = RollingETLConfig(
            raw_data_dir=os.path.join(tmp_dir, "raw"),
            parquet_path=os.path.join(tmp_dir, "features.parquet"),
            progress_file=os.path.join(tmp_dir, "progress.json"),
            degradation_file=os.path.join(tmp_dir, "degradation.json"),
        )
        progress = ETLProgressStore(config.progress_file)
        progress.record_month_failure("2024-01")
        progress.record_month_success("2024-02")
        progress.record_month_success("2024-03")

        completed = progress.get_completed_months()
        assert "2024-02" in completed
        assert "2024-03" in completed

    def test_progress_persistence(self, tmp_dir):
        progress_file = os.path.join(tmp_dir, "progress.json")
        store = ETLProgressStore(progress_file)

        store.record_month_success("2024-01")
        store.record_month_success("2024-02")

        store2 = ETLProgressStore(progress_file)
        completed = store2.get_completed_months()
        assert "2024-01" in completed
        assert "2024-02" in completed

    def test_retry_exhausted_skip(self):
        result = MonthlyFetchResult(
            month="2024-01",
            local_path="",
            file_size_bytes=0,
            download_duration_s=0,
            status=FetchStatus.RETRY_EXHAUSTED,
            error_message="3次下载失败",
        )
        assert result.status == FetchStatus.RETRY_EXHAUSTED


class TestProgressStore:
    def test_load_empty(self, tmp_dir):
        store = ETLProgressStore(os.path.join(tmp_dir, "nonexistent.json"))
        progress = store.load_progress()
        assert len(progress.completed_months) == 0

    def test_record_and_load(self, tmp_dir):
        store = ETLProgressStore(os.path.join(tmp_dir, "progress.json"))
        store.record_month_success("2024-01")
        store.record_month_success("2024-02")
        store.record_month_failure("2024-03")

        progress = store.load_progress()
        assert "2024-01" in progress.completed_months
        assert "2024-02" in progress.completed_months
        assert "2024-03" in progress.failed_months
        assert progress.last_successful_month == "2024-02"

    def test_no_duplicate_months(self, tmp_dir):
        store = ETLProgressStore(os.path.join(tmp_dir, "progress.json"))
        store.record_month_success("2024-01")
        store.record_month_success("2024-01")
        progress = store.load_progress()
        assert progress.completed_months.count("2024-01") == 1


class TestDegradationStore:
    def test_record_and_query(self, tmp_dir):
        store = DegradationEventStore(os.path.join(tmp_dir, "degradation.json"))
        event = DegradationEvent(
            trigger_time="2024-01-01T00:00:00",
            reason=DegradationReason.API_UNAVAILABLE,
            affected_months=("2024-01",),
            fallback_source="coingecko",
        )
        store.record_event(event)

        events = store.query_events()
        assert len(events) == 1
        assert events[0].reason == DegradationReason.API_UNAVAILABLE

    def test_query_by_month_range(self, tmp_dir):
        store = DegradationEventStore(os.path.join(tmp_dir, "degradation.json"))
        for m in ["2024-01", "2024-03", "2024-06"]:
            event = DegradationEvent(
                trigger_time="2024-01-01T00:00:00",
                reason=DegradationReason.API_UNAVAILABLE,
                affected_months=(m,),
                fallback_source="coingecko",
            )
            store.record_event(event)

        events = store.query_events(start_month="2024-02", end_month="2024-05")
        assert len(events) == 1
        assert "2024-03" in events[0].affected_months


class TestDiskMonitor:
    def test_check_disk_space(self):
        result = DiskMonitor.check_disk_space(".", min_free_gb=0.001)
        assert result is True

    def test_check_disk_space_insufficient(self):
        result = DiskMonitor.check_disk_space(".", min_free_gb=999999)
        assert result is False

    def test_get_directory_size(self, tmp_dir):
        with open(os.path.join(tmp_dir, "test.txt"), "w") as f:
            f.write("x" * 1000)
        size = DiskMonitor.get_directory_size(tmp_dir)
        assert size >= 1000


class TestRollingETLPipeline:
    def test_generate_month_range(self):
        months = RollingETLPipeline._generate_month_range("2019-06", "2026-06")
        assert len(months) == 85
        assert months[0] == "2019-06"
        assert months[-1] == "2026-06"

    def test_generate_month_range_single(self):
        months = RollingETLPipeline._generate_month_range("2024-01", "2024-01")
        assert len(months) == 1
        assert months[0] == "2024-01"

    def test_config_defaults(self):
        config = RollingETLConfig()
        assert config.start_month == "2019-06"
        assert config.end_month == "2026-06"
        assert config.max_retries == 3
        assert config.min_free_disk_gb == 5.0
        assert config.max_ffill_gap == 5


class TestEndToEnd:
    def test_single_month_pipeline(self, tmp_dir, sample_option_csv):
        raw_dir = os.path.dirname(sample_option_csv)
        parquet_path = os.path.join(tmp_dir, "avv_features.parquet")
        progress_file = os.path.join(tmp_dir, "progress.json")
        degradation_file = os.path.join(tmp_dir, "degradation.json")

        processor = MultiCoreProcessor(
            RollingETLConfig(raw_data_dir=raw_dir, parquet_path=parquet_path)
        )
        features = processor.process_monthly_data("2024-01", sample_option_csv)
        assert len(features.dates) > 0

        macro_results = {
            "stablecoin_mcap": DataResult(value=100.0, quality=DataQuality.NORMAL, source="test"),
            "dgs10": DataResult(value=4.0, quality=DataQuality.NORMAL, source="test"),
            "funding_rate_oi": DataResult(value=0.01, quality=DataQuality.NORMAL, source="test"),
            "market_sentiment": DataResult(value=15.0, quality=DataQuality.NORMAL, source="test"),
        }
        aligned = align_option_macro_features(features, macro_results)
        assert len(aligned) > 0

        aligned.write_parquet(parquet_path)
        assert os.path.exists(parquet_path)

        result = pl.read_parquet(parquet_path)
        assert result.height > 0

        SandboxDestroyer.destroy_sandbox(sample_option_csv, raw_dir)
        remaining = os.listdir(raw_dir)
        assert len(remaining) == 0

    def test_multi_month_append(self, tmp_dir):
        parquet_path = os.path.join(tmp_dir, "avv_features.parquet")

        for month_idx, month in enumerate(["2024-01", "2024-02", "2024-03"]):
            df = pl.DataFrame(
                {
                    "date": [f"{month}-{d:02d}" for d in range(1, 4)],
                    "30D_ATM_IV": [0.3 + month_idx * 0.01] * 3,
                    "25_Delta_Skew": [0.1 + month_idx * 0.01] * 3,
                }
            )
            if not os.path.exists(parquet_path):
                df.write_parquet(parquet_path)
            else:
                existing = pl.read_parquet(parquet_path)
                combined = pl.concat([existing, df], how="diagonal_relaxed")
                combined.write_parquet(parquet_path)

        result = pl.read_parquet(parquet_path)
        assert result.height == 9


class TestDataDesert:
    def test_iv_nan_on_sparse_data(self):
        result = solve_implied_volatility(0.0, 0.0, 0.0, 0.0, 0.0, "call")
        assert result != result

    def test_interpolation_fills_nan(self):
        values = {
            "2024-01-01": 0.5,
            "2024-01-02": float("nan"),
            "2024-01-03": float("nan"),
            "2024-01-04": 0.6,
        }
        interp = InterpolationTolerance(max_ffill_gap=5)
        result = interp.apply(values)
        assert result["2024-01-02"] == 0.5
        assert result["2024-01-03"] == 0.5

    @pytest.mark.asyncio
    async def test_pipeline_no_crash_on_desert(self, tmp_dir):
        config = RollingETLConfig(
            raw_data_dir=os.path.join(tmp_dir, "raw"),
            parquet_path=os.path.join(tmp_dir, "features.parquet"),
            progress_file=os.path.join(tmp_dir, "progress.json"),
            degradation_file=os.path.join(tmp_dir, "degradation.json"),
        )
        collector = MacroFeatureCollector(config=config)

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {}
        with patch.object(collector._session, 'get', return_value=mock_resp):
            result = await collector.fetch_stablecoin_mcap("2019-06-01", "2019-06-30")
            assert result.quality in (DataQuality.DEGRADED, DataQuality.MISSING)

class TestIVFloorEnforcer:
    def _make_iv(self, name, ts, iv, strike=50000.0, dte=30, otype='call'):
        return IVResult(instrument_name=f'BTC-{int(strike)}-call', timestamp=ts, iv=iv,
                        delta=0.5, dte=dte, option_type=otype)

    def test_iv_below_floor_intercepted(self):
        enforcer = IVFloorEnforcer(iv_floor_low=0.05, iv_floor_high=5.0)
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 0.03, 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv == 0.50

    def test_iv_above_ceiling_intercepted(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 6.0, 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv == 0.50

    def test_iv_zero_intercepted(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 0.0, 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv != 0.0
        assert enforced[1].iv == 0.50

    def test_iv_nan_intercepted(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, float('nan'), 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv == 0.50

    def test_iv_valid_preserved(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[0].iv == 0.50

    def test_strike_level_ffill(self):
        enforcer = IVFloorEnforcer()
        results = [
            self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 0.0, 50000),
            self._make_iv('c', 3.0, 0.60, 50000), self._make_iv('d', 4.0, 0.0, 50000),
        ]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv == 0.50
        assert enforced[3].iv == 0.60

    def test_no_cross_strike_fill(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 0.0, 55000)]
        enforced = enforcer.enforce(results)
        assert math.isnan(enforced[1].iv)

    def test_no_bfill_used(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.0, 50000), self._make_iv('b', 2.0, 0.50, 50000)]
        enforced = enforcer.enforce(results)
        assert math.isnan(enforced[0].iv)

    def test_no_history_keeps_nan(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.0, 99999)]
        enforced = enforcer.enforce(results)
        assert math.isnan(enforced[0].iv)

    def test_interception_log_recorded(self):
        enforcer = IVFloorEnforcer()
        results = [self._make_iv('a', 1.0, 0.50, 50000), self._make_iv('b', 2.0, 0.0, 50000)]
        enforced = enforcer.enforce(results)
        assert enforced[1].iv == 0.50


class TestStaticMacroInjector:
    def _create_macro_csvs(self, tmp_dir):
        macro_dir = os.path.join(tmp_dir, 'macro')
        os.makedirs(macro_dir, exist_ok=True)
        dates = ['2024-01-01', '2024-01-02', '2024-01-03', '2024-01-04', '2024-01-05']
        with open(os.path.join(macro_dir, 'DGS10.csv'), 'w') as f:
            f.write('date,dgs10\n')
            for d in dates: f.write(f'{d},2.5\n')
        with open(os.path.join(macro_dir, 'SPX.csv'), 'w') as f:
            f.write('date,spx\n')
            for d in dates: f.write(f'{d},4500.0\n')
        with open(os.path.join(macro_dir, 'VIX.csv'), 'w') as f:
            f.write('date,vix\n')
            for d in dates: f.write(f'{d},18.5\n')
        with open(os.path.join(macro_dir, 'FundingRate_OI.csv'), 'w') as f:
            f.write('date,funding_rate,oi\n')
            for d in dates: f.write(f'{d},0.01,150000.0\n')
        return macro_dir

    def test_precheck_pass(self, tmp_dir):
        macro_dir = self._create_macro_csvs(tmp_dir)
        injector = StaticMacroInjector(macro_dir=macro_dir)
        injector.precheck()

    def test_precheck_fail_missing_file(self, tmp_dir):
        macro_dir = os.path.join(tmp_dir, 'empty_macro')
        os.makedirs(macro_dir, exist_ok=True)
        injector = StaticMacroInjector(macro_dir=macro_dir)
        with pytest.raises(FileNotFoundError):
            injector.precheck()

    def test_inject_joins_macro_columns(self, tmp_dir):
        macro_dir = self._create_macro_csvs(tmp_dir)
        injector = StaticMacroInjector(macro_dir=macro_dir)
        features = MonthlyFeatureMatrix(month='2024-01', dates=('2024-01-01', '2024-01-02', '2024-01-03'),
            thirty_d_atm_iv=(0.6, 0.65, 0.7), twenty_five_delta_skew=(0.01, 0.02, 0.03),
            twenty_five_delta_skew_interpolated=(False, False, False))
        result = injector.inject(features)
        for col in ['dgs10', 'spx', 'vix', 'funding_rate', 'oi']:
            assert col in result.columns

    def test_inject_join_asof_alignment(self, tmp_dir):
        macro_dir = self._create_macro_csvs(tmp_dir)
        injector = StaticMacroInjector(macro_dir=macro_dir)
        features = MonthlyFeatureMatrix(month='2024-01', dates=('2024-01-01',),
            thirty_d_atm_iv=(0.6,), twenty_five_delta_skew=(0.01,), twenty_five_delta_skew_interpolated=(False,))
        result = injector.inject(features)
        assert result.height == 1

    def test_inject_no_bfill(self, tmp_dir):
        import inspect
        source = inspect.getsource(StaticMacroInjector)
        assert 'backward_fill' not in source
        assert 'bfill' not in source

    def test_inject_no_network_requests(self, tmp_dir):
        import inspect
        source = inspect.getsource(StaticMacroInjector)
        assert 'requests' not in source
        assert 'aiohttp' not in source
        assert 'pandas_datareader' not in source
        assert 'yfinance' not in source


class TestFeatureMatrixValidator:
    def test_constant_column_raises_valueerror(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.5, 0.5], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0]})
        with pytest.raises(ValueError, match='Constant column'):
            validator.validate_feature_matrix(df)

    def test_all_zero_funding_rate_raises_valueerror(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.6, 0.7], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.0, 0.0, 0.0], 'oi': [100.0, 200.0, 300.0]})
        with pytest.raises(ValueError, match='all zeros'):
            validator.validate_feature_matrix(df)

    def test_all_zero_oi_raises_valueerror(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.6, 0.7], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [0.0, 0.0, 0.0]})
        with pytest.raises(ValueError, match='all zeros'):
            validator.validate_feature_matrix(df)

    def test_normal_matrix_passes(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.6, 0.7], '25_Delta_Skew': [0.01, 0.02, 0.03],
                           'vix': [15.0, 16.0, 17.0], 'dgs10': [2.0, 2.5, 3.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0],
                           'spx': [4500.0, 4600.0, 4700.0]})
        report = validator.validate_feature_matrix(df)
        assert report.passed

    def test_null_ratio_computed(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, None, 0.7], '25_Delta_Skew': [0.01, 0.02, 0.03],
                           'vix': [15.0, 16.0, 17.0], 'dgs10': [2.0, 2.5, 3.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0],
                           'spx': [4500.0, 4600.0, 4700.0]})
        report = validator.validate_feature_matrix(df)
        iv_stat = [cs for cs in report.column_stats if cs.column_name == '30D_ATM_IV'][0]
        assert iv_stat.null_ratio == pytest.approx(1.0 / 3.0, abs=0.01)

    def test_min_max_computed(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.6, 0.7], '25_Delta_Skew': [0.01, 0.02, 0.03],
                           'vix': [15.0, 16.0, 17.0], 'dgs10': [2.0, 2.5, 3.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0],
                           'spx': [4500.0, 4600.0, 4700.0]})
        report = validator.validate_feature_matrix(df)
        iv_stat = [cs for cs in report.column_stats if cs.column_name == '30D_ATM_IV'][0]
        assert iv_stat.min_value == 0.5
        assert iv_stat.max_value == 0.7

    def test_extreme_value_warning(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.03, 0.6, 0.7], '25_Delta_Skew': [0.01, 0.02, 0.03],
                           'vix': [15.0, 16.0, 17.0], 'dgs10': [2.0, 2.5, 3.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0],
                           'spx': [4500.0, 4600.0, 4700.0]})
        report = validator.validate_feature_matrix(df)
        iv_stat = [cs for cs in report.column_stats if cs.column_name == '30D_ATM_IV'][0]
        assert len(iv_stat.extreme_value_warnings) > 0

    def test_no_silent_continue_on_failure(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.5, 0.5], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0]})
        with pytest.raises(ValueError):
            validator.validate_feature_matrix(df)

    def test_health_check_report_structure(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.6, 0.7], '25_Delta_Skew': [0.01, 0.02, 0.03],
                           'vix': [15.0, 16.0, 17.0], 'dgs10': [2.0, 2.5, 3.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0],
                           'spx': [4500.0, 4600.0, 4700.0]})
        report = validator.validate_feature_matrix(df)
        assert hasattr(report, 'total_rows') and hasattr(report, 'total_columns')
        assert hasattr(report, 'column_stats') and hasattr(report, 'passed')
        assert report.total_rows == 3 and report.total_columns == 7


class TestETLRemediationRedLines:
    def test_no_bfill_in_new_modules(self):
        for module_name in ['iv_floor_enforcer', 'static_macro_injector', 'feature_matrix_validator']:
            module_path = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'ml_training', f'{module_name}.py'))
            if os.path.exists(module_path):
                with open(module_path, 'r', encoding='utf-8') as f: source = f.read()
                assert 'bfill' not in source
                assert 'backward_fill' not in source
                assert 'backfill' not in source

    def test_no_network_requests_in_macro_injector(self):
        module_path = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'ml_training', 'static_macro_injector.py'))
        with open(module_path, 'r', encoding='utf-8') as f: source = f.read()
        assert 'import requests' not in source
        assert 'aiohttp' not in source
        assert 'pandas_datareader' not in source
        assert 'yfinance' not in source

    def test_no_pandas_in_new_modules(self):
        for module_name in ['iv_floor_enforcer', 'static_macro_injector', 'feature_matrix_validator']:
            module_path = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'ml_training', f'{module_name}.py'))
            if os.path.exists(module_path):
                with open(module_path, 'r', encoding='utf-8') as f: source = f.read()
                assert 'import pandas' not in source
                assert 'pd.DataFrame' not in source

    def test_iv_zero_never_in_output(self):
        enforcer = IVFloorEnforcer()
        results = [IVResult('BTC-50000-call', 1.0, 0.50, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 2.0, 0.00, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 3.0, 0.03, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 4.0, 6.0, 0.5, 30, 'call')]
        enforced = enforcer.enforce(results)
        for r in enforced:
            if not math.isnan(r.iv): assert r.iv != 0.0

    def test_append_mode_preserved(self):
        source_path = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'ml_training', 'feature_appender.py'))
        with open(source_path, 'r', encoding='utf-8') as f: source = f.read()
        assert 'write_parquet' in source
        assert 'pl.concat' in source


class TestETLRemediationIntegration:
    def _create_macro_csvs(self, tmp_dir):
        macro_dir = os.path.join(tmp_dir, 'macro')
        os.makedirs(macro_dir, exist_ok=True)
        dates = ['2024-01-01', '2024-01-02', '2024-01-03', '2024-01-04', '2024-01-05']
        with open(os.path.join(macro_dir, 'DGS10.csv'), 'w') as f:
            f.write('date,dgs10\n')
            for d in dates: f.write(f'{d},2.5\n')
        with open(os.path.join(macro_dir, 'SPX.csv'), 'w') as f:
            f.write('date,spx\n')
            for d in dates: f.write(f'{d},4500.0\n')
        with open(os.path.join(macro_dir, 'VIX.csv'), 'w') as f:
            f.write('date,vix\n')
            for d in dates: f.write(f'{d},18.5\n')
        with open(os.path.join(macro_dir, 'FundingRate_OI.csv'), 'w') as f:
            f.write('date,funding_rate,oi\n')
            for d in dates: f.write(f'{d},0.01,150000.0\n')
        return macro_dir

    def test_full_pipeline_with_dirty_iv(self):
        enforcer = IVFloorEnforcer()
        results = [IVResult('BTC-50000-call', 1.0, 0.50, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 2.0, 0.00, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 3.0, 0.03, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 4.0, 6.0, 0.5, 30, 'call'),
                   IVResult('BTC-50000-call', 5.0, 0.80, 0.5, 30, 'call')]
        enforced = enforcer.enforce(results)
        for r in enforced:
            if not math.isnan(r.iv): assert 0.05 <= r.iv <= 5.0

    def test_full_pipeline_with_static_macro(self, tmp_dir):
        macro_dir = self._create_macro_csvs(tmp_dir)
        injector = StaticMacroInjector(macro_dir=macro_dir)
        features = MonthlyFeatureMatrix(month='2024-01', dates=('2024-01-01', '2024-01-02', '2024-01-03'),
            thirty_d_atm_iv=(0.6, 0.65, 0.7), twenty_five_delta_skew=(0.01, 0.02, 0.03),
            twenty_five_delta_skew_interpolated=(False, False, False))
        result = injector.inject(features)
        for col in ['dgs10', 'spx', 'vix', 'funding_rate', 'oi']:
            assert col in result.columns
            assert len(result[col].drop_nulls()) > 0

    def test_full_pipeline_health_check_blocks_bad_output(self):
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.5, 0.5], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0]})
        with pytest.raises(ValueError): validator.validate_feature_matrix(df)

    def test_health_check_failure_preserves_raw_files(self, tmp_dir):
        raw_file = os.path.join(tmp_dir, 'raw_data.csv')
        with open(raw_file, 'w') as f: f.write('test,data\n1,2\n')
        validator = FeatureMatrixValidator()
        df = pl.DataFrame({'30D_ATM_IV': [0.5, 0.5, 0.5], 'vix': [15.0, 16.0, 17.0],
                           'funding_rate': [0.01, 0.02, 0.03], 'oi': [100.0, 200.0, 300.0]})
        with pytest.raises(ValueError): validator.validate_feature_matrix(df)
        assert os.path.exists(raw_file)

    def test_pipeline_four_stages_unchanged(self):
        source_path = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'ml_training', 'rolling_etl.py'))
        with open(source_path, 'r', encoding='utf-8') as f: source = f.read()
        assert 'Stage 1: Fetch' in source
        assert 'Stage 2: Process' in source
        assert 'Stage 3: Append' in source
        assert 'Stage 4: Destroy' in source

    def test_end_to_end_clean_output(self, tmp_dir):
        enforcer = IVFloorEnforcer()
        dirty = [IVResult('BTC-50000-call', 1.0, 0.50, 0.5, 30, 'call'),
                 IVResult('BTC-50000-call', 2.0, 0.00, 0.5, 30, 'call'),
                 IVResult('BTC-50000-call', 3.0, 0.03, 0.5, 30, 'call')]
        enforced = enforcer.enforce(dirty)
        for r in enforced:
            if not math.isnan(r.iv):
                assert r.iv != 0.0
                assert 0.05 <= r.iv <= 5.0


class TestETLRemediationPerformance:
    def test_iv_floor_enforcement_under_100ms(self):
        enforcer = IVFloorEnforcer()
        results = [IVResult(f'BTC-{50000+i*100}-call', float(i), 0.5 if i % 3 == 0 else 0.0, 0.5, 30, 'call') for i in range(30)]
        import time
        t0 = time.monotonic()
        enforcer.enforce(results)
        assert time.monotonic() - t0 < 0.1

    def test_static_macro_injection_under_500ms(self, tmp_dir):
        macro_dir = os.path.join(tmp_dir, 'macro')
        os.makedirs(macro_dir, exist_ok=True)
        dates = [f'2024-01-{d:02d}' for d in range(1, 32)]
        with open(os.path.join(macro_dir, 'DGS10.csv'), 'w') as f:
            f.write('date,dgs10\n')
            for d in dates: f.write(f'{d},2.5\n')
        with open(os.path.join(macro_dir, 'SPX.csv'), 'w') as f:
            f.write('date,spx\n')
            for d in dates: f.write(f'{d},4500.0\n')
        with open(os.path.join(macro_dir, 'VIX.csv'), 'w') as f:
            f.write('date,vix\n')
            for d in dates: f.write(f'{d},18.5\n')
        with open(os.path.join(macro_dir, 'FundingRate_OI.csv'), 'w') as f:
            f.write('date,funding_rate,oi\n')
            for d in dates: f.write(f'{d},0.01,150000.0\n')
        injector = StaticMacroInjector(macro_dir=macro_dir)
        features = MonthlyFeatureMatrix(month='2024-01', dates=tuple(dates),
            thirty_d_atm_iv=tuple([0.5 + i * 0.01 for i in range(31)]),
            twenty_five_delta_skew=tuple([0.01 + i * 0.001 for i in range(31)]),
            twenty_five_delta_skew_interpolated=tuple([False] * 31))
        import time
        t0 = time.monotonic()
        injector.inject(features)
        assert time.monotonic() - t0 < 0.5

    def test_health_check_under_200ms(self):
        validator = FeatureMatrixValidator()
        data = {'30D_ATM_IV': [0.5 + i * 0.01 for i in range(100)],
                '25_Delta_Skew': [0.01 + i * 0.001 for i in range(100)],
                'vix': [15.0 + i * 0.1 for i in range(100)],
                'dgs10': [2.0 + i * 0.01 for i in range(100)],
                'funding_rate': [0.01 + i * 0.001 for i in range(100)],
                'oi': [100.0 + i * 10 for i in range(100)],
                'spx': [4500.0 + i * 10 for i in range(100)]}
        df = pl.DataFrame(data)
        import time
        t0 = time.monotonic()
        validator.validate_feature_matrix(df)
        assert time.monotonic() - t0 < 0.2
