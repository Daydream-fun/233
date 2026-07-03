import pytest

from src.layer5_evolution.ema_soft_updater import EMASoftUpdater


class TestEMABlendComputation:
    def test_compute_blended_exact(self):
        updater = EMASoftUpdater(tau=0.1)
        result = updater.compute_blended(1.0, 2.0)
        expected = 0.1 * 2.0 + 0.9 * 1.0
        assert abs(result - expected) < 1e-10

    def test_compute_blended_zero_old(self):
        updater = EMASoftUpdater(tau=0.1)
        result = updater.compute_blended(0.0, 1.0)
        assert abs(result - 0.1) < 1e-10

    def test_compute_blended_same_values(self):
        updater = EMASoftUpdater(tau=0.1)
        result = updater.compute_blended(5.0, 5.0)
        assert abs(result - 5.0) < 1e-10

    def test_compute_blended_negative(self):
        updater = EMASoftUpdater(tau=0.1)
        result = updater.compute_blended(-1.0, 1.0)
        expected = 0.1 * 1.0 + 0.9 * (-1.0)
        assert abs(result - expected) < 1e-10


class TestEMAUpdate:
    def test_update_per_key_fusion(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"a": 1.0, "b": 2.0}
        new = {"a": 3.0, "b": 4.0}
        result = updater.update(old, new)
        expected_a = 0.1 * 3.0 + 0.9 * 1.0
        expected_b = 0.1 * 4.0 + 0.9 * 2.0
        assert abs(result["a"] - expected_a) < 1e-10
        assert abs(result["b"] - expected_b) < 1e-10

    def test_update_new_key_added(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"a": 1.0}
        new = {"a": 2.0, "c": 5.0}
        result = updater.update(old, new)
        assert result["c"] == 5.0

    def test_update_preserves_old_on_type_error(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"a": 1.0}
        new = {"a": "invalid"}
        result = updater.update(old, new)
        assert result["a"] == 1.0

    def test_update_history_recorded(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"a": 1.0}
        new = {"a": 2.0}
        updater.update(old, new)
        history = updater.get_update_history()
        assert len(history) == 1

    def test_clear_history(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"a": 1.0}
        new = {"a": 2.0}
        updater.update(old, new)
        updater.clear_history()
        assert len(updater.get_update_history()) == 0

    def test_tau_property(self):
        updater = EMASoftUpdater(tau=0.1)
        assert updater.tau == 0.1

    def test_update_moat_enforcement(self):
        updater = EMASoftUpdater(tau=0.1)
        old = {"max_margin_ratio": 0.10}
        new = {"max_margin_ratio": 0.50}
        result = updater.update(old, new)
        assert result["max_margin_ratio"] <= 0.15

    def test_update_multiple_iterations(self):
        updater = EMASoftUpdater(tau=0.1)
        params = {"a": 0.0}
        for i in range(100):
            params = updater.update(params, {"a": 10.0})
        assert abs(params["a"] - 10.0) < 0.5