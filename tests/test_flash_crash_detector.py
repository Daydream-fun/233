import time
import pytest
from unittest.mock import MagicMock

from src.layer4_execution.flash_crash_detector import FlashCrashDetector


class TestFlashCrashDetector:

    def test_no_crash_normal_price(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        for i in range(10):
            detector.update_price(100000.0 + i * 10, now - 10 + i)
        assert not detector.is_flash_crash_active

    def test_detect_crash_5pct_drop(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 30)
        detector.update_price(94000.0, now)
        assert detector.is_flash_crash_active

    def test_no_crash_gradual_decline(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        for i in range(10):
            detector.update_price(100000.0 - i * 400, now - 9 + i)
        assert not detector.is_flash_crash_active

    def test_can_open_new_position_normal(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now)
        assert detector.can_open_new_position()

    def test_cannot_open_during_crash(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 30)
        detector.update_price(94000.0, now)
        assert not detector.can_open_new_position()

    def test_close_position_allowed_during_crash(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 30)
        detector.update_price(94000.0, now)
        assert detector.can_close_position()

    def test_doom_hedge_allowed_during_crash(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 30)
        detector.update_price(94000.0, now)
        assert detector.can_doom_hedge()

    def test_protection_expires_after_5min(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 400)
        detector.update_price(94000.0, now - 400)
        assert not detector.is_flash_crash_active

    def test_protection_stays_active_within_5min(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 200)
        detector.update_price(94000.0, now - 200)
        detector.update_price(95000.0, now)
        assert detector.is_flash_crash_active

    def test_publishes_alert_on_crash(self):
        redis_bus = MagicMock()
        detector = FlashCrashDetector(
            threshold_pct=5.0,
            window_seconds=60,
            protection_duration_seconds=300,
            redis_bus=redis_bus,
        )
        now = time.time()
        detector.update_price(100000.0, now - 30)
        detector.update_price(94000.0, now)
        redis_bus.publish.assert_called()
        call_args = redis_bus.publish.call_args
        assert call_args[0][0] == "system:alert"
        assert call_args[0][1]["level"] == "CRITICAL"

    def test_sliding_window_only_recent_data(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        now = time.time()
        detector.update_price(100000.0, now - 120)
        detector.update_price(100000.0, now - 10)
        detector.update_price(94000.0, now)
        assert detector.is_flash_crash_active

    def test_empty_window_no_crash(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        assert not detector.is_flash_crash_active

    def test_single_price_no_crash(self):
        detector = FlashCrashDetector(threshold_pct=5.0, window_seconds=60, protection_duration_seconds=300)
        detector.update_price(100000.0, time.time())
        assert not detector.is_flash_crash_active