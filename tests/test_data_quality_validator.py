import time
import pytest

from src.layer1_ingestion.data_quality_validator import DataQualityValidator, ValidationResult


class TestDataQualityValidator:

    def test_valid_data_point(self):
        validator = DataQualityValidator()
        result = validator.validate({"price": 50000.0, "timestamp": time.time()})
        assert result.is_valid
        assert len(result.errors) == 0

    def test_negative_price_rejected(self):
        validator = DataQualityValidator()
        result = validator.validate({"price": -1.0, "timestamp": time.time()})
        assert not result.is_valid
        assert any("price" in e.lower() for e in result.errors)

    def test_zero_price_rejected(self):
        validator = DataQualityValidator()
        result = validator.validate({"price": 0.0, "timestamp": time.time()})
        assert not result.is_valid

    def test_timestamp_not_increasing(self):
        validator = DataQualityValidator()
        validator.validate({"price": 50000.0, "timestamp": 1000.0})
        result = validator.validate({"price": 50000.0, "timestamp": 999.0})
        assert not result.is_valid
        assert any("timestamp" in e.lower() for e in result.errors)

    def test_abnormal_jump_over_50pct(self):
        validator = DataQualityValidator()
        validator.validate({"price": 100.0, "timestamp": 1000.0})
        result = validator.validate({"price": 160.0, "timestamp": 1001.0})
        assert len(result.warnings) > 0

    def test_normal_price_change(self):
        validator = DataQualityValidator()
        validator.validate({"price": 100.0, "timestamp": 1000.0})
        result = validator.validate({"price": 105.0, "timestamp": 1001.0})
        assert result.is_valid
        assert len(result.warnings) == 0

    def test_check_continuity_valid(self):
        validator = DataQualityValidator()
        result = validator.check_continuity(1000.0, 1001.0, 1.0)
        assert result.is_valid

    def test_check_continuity_gap(self):
        validator = DataQualityValidator()
        result = validator.check_continuity(1000.0, 1005.0, 1.0)
        assert not result.is_valid
        assert len(result.errors) > 0

    def test_check_continuity_within_tolerance(self):
        validator = DataQualityValidator()
        result = validator.check_continuity(1000.0, 1001.5, 1.0)
        assert result.is_valid

    def test_validation_result_dataclass(self):
        result = ValidationResult(is_valid=True, errors=[], warnings=[])
        assert result.is_valid
        assert result.errors == []
        assert result.warnings == []

    def test_publishes_alert_on_invalid_data(self):
        from unittest.mock import MagicMock
        redis_bus = MagicMock()
        validator = DataQualityValidator(redis_bus=redis_bus)
        validator.validate({"price": -1.0, "timestamp": time.time()})
        redis_bus.publish.assert_called()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "system:alert"
        assert call_args[0][1]["level"] == "WARNING"

    def test_nan_price_rejected(self):
        validator = DataQualityValidator()
        result = validator.validate({"price": float("nan"), "timestamp": time.time()})
        assert not result.is_valid

    def test_inf_price_rejected(self):
        validator = DataQualityValidator()
        result = validator.validate({"price": float("inf"), "timestamp": time.time()})
        assert not result.is_valid