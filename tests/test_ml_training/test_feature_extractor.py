import pytest
import polars as pl

from src.ml_training.data_loader_features import FeatureExtractor


class TestFeatureExtractor:
    def test_30d_atm_iv_extraction(self, synthetic_option_ticks):
        extractor = FeatureExtractor()
        features = extractor.extract_daily_features(synthetic_option_ticks, risk_free_rate=0.05)
        assert len(features) > 0
        assert "atm_iv_30d" in features.columns
        non_null = features.filter(pl.col("atm_iv_30d").is_not_null())
        assert len(non_null) > 0

    def test_25_delta_skew_extraction(self, synthetic_option_ticks):
        extractor = FeatureExtractor()
        features = extractor.extract_daily_features(synthetic_option_ticks, risk_free_rate=0.05)
        assert "delta_skew_25" in features.columns

    def test_insufficient_option_data(self):
        empty_df = pl.DataFrame({
            "timestamp": [], "instrument_name": [], "underlying_price": [],
            "strike": [], "option_type": [], "expiry_ts": [],
            "mark_price": [], "best_bid": [], "best_ask": [], "open_interest": [],
            "dte": [], "date": [],
        })
        extractor = FeatureExtractor()
        features = extractor.extract_daily_features(empty_df)
        assert len(features) == 0