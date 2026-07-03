import pytest
from unittest.mock import MagicMock

from src.layer4_execution.loss_circuit_breaker import LossCircuitBreaker


class TestLossCircuitBreaker:

    def test_no_breaker_with_profit(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", 100.0)
        cb.update_daily_pnl("2024-01-02", 200.0)
        cb.update_daily_pnl("2024-01-03", 150.0)
        assert not cb.is_circuit_break_active

    def test_breaker_after_3_consecutive_losses(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        cb.update_daily_pnl("2024-01-03", -150.0)
        assert cb.is_circuit_break_active

    def test_no_breaker_with_mixed_pnl(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", 50.0)
        cb.update_daily_pnl("2024-01-03", -150.0)
        assert not cb.is_circuit_break_active

    def test_reduction_ratio_default(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        cb.update_daily_pnl("2024-01-03", -150.0)
        assert cb.get_position_reduction_ratio() == 0.5

    def test_reduction_ratio_zero_when_inactive(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", 100.0)
        assert cb.get_position_reduction_ratio() == 0.0

    def test_breaker_resets_after_profit(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        cb.update_daily_pnl("2024-01-03", -150.0)
        assert cb.is_circuit_break_active
        cb.update_daily_pnl("2024-01-04", 50.0)
        assert not cb.is_circuit_break_active

    def test_2_losses_not_enough(self):
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        assert not cb.is_circuit_break_active

    def test_publishes_alert_on_activation(self):
        redis_bus = MagicMock()
        cb = LossCircuitBreaker(consecutive_days=3, reduction_ratio=0.5, redis_bus=redis_bus)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        cb.update_daily_pnl("2024-01-03", -150.0)
        redis_bus.publish.assert_called()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "system:alert"
        assert call_args[0][1]["level"] == "WARNING"

    def test_custom_consecutive_days(self):
        cb = LossCircuitBreaker(consecutive_days=2, reduction_ratio=0.5)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        assert cb.is_circuit_break_active

    def test_custom_reduction_ratio(self):
        cb = LossCircuitBreaker(consecutive_days=2, reduction_ratio=0.3)
        cb.update_daily_pnl("2024-01-01", -100.0)
        cb.update_daily_pnl("2024-01-02", -200.0)
        assert cb.get_position_reduction_ratio() == 0.3