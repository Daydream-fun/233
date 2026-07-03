import pytest

from src.layer5_evolution.parameter_moat import ParameterMoat, PARAMETER_MOAT


class TestParameterMoatTruncation:
    @pytest.mark.parametrize("key,over_value,limit", [
        ("max_margin_ratio", 0.20, 0.15),
        ("max_delta_abs", 0.50, 0.30),
        ("profit_take_threshold", 0.60, 0.50),
        ("force_roll_dte", 30, 21),
        ("doom_put_delta_max", 0.05, 0.02),
        ("doom_put_min_dte", 200, 180),
        ("soft_update_tau", 0.20, 0.1),
    ])
    def test_truncation_above_limit(self, key, over_value, limit):
        moat = ParameterMoat()
        params = {key: over_value}
        result = moat.enforce(params)
        if key in {"force_roll_dte", "doom_put_min_dte"}:
            assert result[key] == int(limit)
        else:
            assert abs(result[key] - limit) < 1e-10

    @pytest.mark.parametrize("key,within_value", [
        ("max_margin_ratio", 0.10),
        ("max_delta_abs", 0.20),
        ("profit_take_threshold", 0.30),
        ("force_roll_dte", 15),
        ("doom_put_delta_max", 0.01),
        ("doom_put_min_dte", 90),
        ("soft_update_tau", 0.05),
    ])
    def test_no_truncation_within_limit(self, key, within_value):
        moat = ParameterMoat()
        params = {key: within_value}
        result = moat.enforce(params)
        if key in {"force_roll_dte", "doom_put_min_dte"}:
            assert result[key] == within_value
        else:
            assert abs(result[key] - within_value) < 1e-10

    def test_target_delta_absolute_truncation(self):
        moat = ParameterMoat()
        params = {"target_delta": 0.50}
        result = moat.enforce(params)
        assert abs(result["target_delta"] - 0.30) < 1e-10

    def test_target_delta_negative_truncation(self):
        moat = ParameterMoat()
        params = {"target_delta": -0.50}
        result = moat.enforce(params)
        assert abs(result["target_delta"] - 0.30) < 1e-10

    def test_target_delta_within_limit(self):
        moat = ParameterMoat()
        params = {"target_delta": 0.15}
        result = moat.enforce(params)
        assert abs(result["target_delta"] - 0.15) < 1e-10

    def test_unknown_key_untouched(self):
        moat = ParameterMoat()
        params = {"custom_param": 999.0}
        result = moat.enforce(params)
        assert result["custom_param"] == 999.0


class TestParameterMoatLogging:
    def test_truncation_logged(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.20}
        moat.enforce(params)
        log = moat.get_truncation_log()
        assert len(log) == 1
        assert log[0]["key"] == "max_margin_ratio"
        assert log[0]["original"] == 0.20
        assert abs(log[0]["truncated"] - 0.15) < 1e-10

    def test_no_log_when_no_truncation(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.10}
        moat.enforce(params)
        log = moat.get_truncation_log()
        assert len(log) == 0

    def test_clear_truncation_log(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.20}
        moat.enforce(params)
        moat.clear_truncation_log()
        assert len(moat.get_truncation_log()) == 0

    def test_multiple_truncations_logged(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.20, "max_delta_abs": 0.50}
        moat.enforce(params)
        log = moat.get_truncation_log()
        assert len(log) == 2


class TestParameterMoatHelpers:
    def test_is_moated_key(self):
        moat = ParameterMoat()
        assert moat.is_moated_key("max_margin_ratio") is True
        assert moat.is_moated_key("target_delta") is True
        assert moat.is_moated_key("unknown") is False

    def test_get_hard_limit(self):
        moat = ParameterMoat()
        assert abs(moat.get_hard_limit("max_margin_ratio") - 0.15) < 1e-10
        assert moat.get_hard_limit("unknown") is None

    def test_validate_all_pass(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.10, "max_delta_abs": 0.20}
        assert moat.validate_all(params) is True

    def test_validate_all_fail(self):
        moat = ParameterMoat()
        params = {"max_margin_ratio": 0.20}
        assert moat.validate_all(params) is False

    def test_validate_all_target_delta_fail(self):
        moat = ParameterMoat()
        params = {"target_delta": 0.50}
        assert moat.validate_all(params) is False