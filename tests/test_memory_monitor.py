import pytest
from unittest.mock import MagicMock, patch

from src.infrastructure.memory_monitor import MemoryMonitor, MemoryLevel, MemoryStatus


class TestMemoryMonitor:

    def test_normal_memory(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.0 * 1024**3, percent=12.5)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.level == MemoryLevel.NORMAL
            assert not status.should_degrade

    def test_warning_memory(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.6 * 1024**3, percent=20.0)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.level == MemoryLevel.WARNING
            assert not status.should_degrade

    def test_critical_memory(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=2.5 * 1024**3, percent=31.25)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.level == MemoryLevel.CRITICAL
            assert status.should_degrade

    def test_warning_threshold_1_5gb(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.5 * 1024**3, percent=18.75)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.level == MemoryLevel.WARNING

    def test_critical_threshold_2gb(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=2.0 * 1024**3, percent=25.0)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.level == MemoryLevel.CRITICAL
            assert status.should_degrade

    def test_status_fields(self):
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.0 * 1024**3, percent=12.5)
            monitor = MemoryMonitor()
            status = monitor.check()
            assert status.used_gb == pytest.approx(1.0, abs=0.01)
            assert status.total_gb == pytest.approx(8.0, abs=0.01)
            assert status.percent == pytest.approx(12.5, abs=0.1)

    def test_publishes_warning_alert(self):
        redis_bus = MagicMock()
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.6 * 1024**3, percent=20.0)
            monitor = MemoryMonitor(redis_bus=redis_bus)
            monitor.check()
            redis_bus.publish.assert_called()
            call_args = redis_bus.publish.call_args
            assert call_args[0][0] == "system:alert"
            assert call_args[0][1]["level"] == "WARNING"

    def test_publishes_critical_alert(self):
        redis_bus = MagicMock()
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=2.5 * 1024**3, percent=31.25)
            monitor = MemoryMonitor(redis_bus=redis_bus)
            monitor.check()
            redis_bus.publish.assert_called()
            call_args = redis_bus.publish.call_args
            assert call_args[0][0] == "system:alert"
            assert call_args[0][1]["level"] == "CRITICAL"

    def test_no_alert_when_normal(self):
        redis_bus = MagicMock()
        with patch("psutil.virtual_memory") as mock_vm:
            mock_vm.return_value = MagicMock(total=8 * 1024**3, used=1.0 * 1024**3, percent=12.5)
            monitor = MemoryMonitor(redis_bus=redis_bus)
            monitor.check()
            redis_bus.publish.assert_not_called()