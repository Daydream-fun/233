import time
from unittest.mock import patch

from src.infrastructure.alert_deduplicator import AlertDeduplicator


def test_should_send_first_time_returns_true():
    dedup = AlertDeduplicator()
    assert dedup.should_send("margin:WARNING:0.1300") is True


def test_should_send_returns_false_within_window():
    dedup = AlertDeduplicator(dedup_window_seconds=300.0)
    dedup.record_sent("margin:WARNING:0.1300")
    assert dedup.should_send("margin:WARNING:0.1300") is False


def test_should_send_returns_true_after_window():
    dedup = AlertDeduplicator(dedup_window_seconds=300.0)
    dedup.record_sent("margin:WARNING:0.1300")
    with patch("src.infrastructure.alert_deduplicator.time") as mock_time:
        mock_time.time.return_value = time.time() + 301.0
        assert dedup.should_send("margin:WARNING:0.1300") is True


def test_different_keys_independent():
    dedup = AlertDeduplicator(dedup_window_seconds=300.0)
    dedup.record_sent("margin:WARNING:0.1300")
    assert dedup.should_send("margin:WARNING:0.1300") is False
    assert dedup.should_send("delta:WARNING:0.3000") is True


def test_record_sent_updates_timestamp():
    dedup = AlertDeduplicator(dedup_window_seconds=300.0)
    t0 = time.time()
    dedup.record_sent("key_a")
    assert dedup._last_sent["key_a"] >= t0 - 1


def test_clear_resets_all():
    dedup = AlertDeduplicator(dedup_window_seconds=300.0)
    dedup.record_sent("key_a")
    dedup.record_sent("key_b")
    dedup.clear()
    assert dedup.should_send("key_a") is True
    assert dedup.should_send("key_b") is True