from unittest.mock import MagicMock

from src.infrastructure.alert_deduplicator import AlertDeduplicator
from src.infrastructure.alert_rules import AlertRules


def test_margin_ratio_warning():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_margin_ratio(0.13)
    assert result == "WARNING"


def test_margin_ratio_critical():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_margin_ratio(0.16)
    assert result == "CRITICAL"


def test_margin_ratio_normal():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_margin_ratio(0.10)
    assert result is None


def test_margin_ratio_boundary_warning():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_margin_ratio(0.1201)
    assert result == "WARNING"


def test_margin_ratio_boundary_critical():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_margin_ratio(0.1501)
    assert result == "CRITICAL"


def test_portfolio_delta_warning():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_portfolio_delta(0.30)
    assert result == "WARNING"


def test_portfolio_delta_normal():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_portfolio_delta(0.20)
    assert result is None


def test_portfolio_delta_negative():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_portfolio_delta(-0.30)
    assert result == "WARNING"


def test_doom_hedge_failures_warning():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_doom_hedge_failures(3)
    assert result == "WARNING"


def test_doom_hedge_failures_critical():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_doom_hedge_failures(7)
    assert result == "CRITICAL"


def test_doom_hedge_failures_normal():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_doom_hedge_failures(2)
    assert result is None


def test_doom_hedge_failures_boundary_warning():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_doom_hedge_failures(3)
    assert result == "WARNING"


def test_doom_hedge_failures_boundary_critical():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result = rules.check_doom_hedge_failures(7)
    assert result == "CRITICAL"


def test_alert_dedup_suppresses_duplicate():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result1 = rules.check_margin_ratio(0.13)
    assert result1 == "WARNING"
    result2 = rules.check_margin_ratio(0.13)
    assert result2 is None


def test_alert_dedup_different_levels_not_suppressed():
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup)
    result1 = rules.check_margin_ratio(0.13)
    assert result1 == "WARNING"
    result2 = rules.check_margin_ratio(0.16)
    assert result2 == "CRITICAL"


def test_alert_publishes_to_redis():
    bus = MagicMock()
    dedup = AlertDeduplicator()
    rules = AlertRules(dedup, redis_bus=bus)
    rules.check_margin_ratio(0.16)
    bus.publish.assert_called_once()
    call_args = bus.publish.call_args
    assert call_args[0][0] == "system:alert"
    assert call_args[0][1]["alert_level"] == "CRITICAL"