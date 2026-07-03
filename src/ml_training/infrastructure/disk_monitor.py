import shutil
import os
from typing import Tuple

from src.ml_training.infrastructure.structured_logger import setup_logger

logger = setup_logger(__name__)


class DiskMonitor:
    @staticmethod
    def check_disk_space(path: str, min_free_gb: float = 5.0) -> bool:
        try:
            target = path
            if os.path.isfile(target):
                target = os.path.dirname(target)
            if not os.path.exists(target):
                target = os.path.dirname(target) if os.path.dirname(target) else "."
            usage = shutil.disk_usage(target)
            free_gb = usage.free / (1024 ** 3)
            if free_gb < min_free_gb:
                logger.warn(
                    "disk_space_low",
                    path=target,
                    free_gb=round(free_gb, 2),
                    min_free_gb=min_free_gb,
                )
                return False
            return True
        except Exception as e:
            logger.error("disk_check_failed", path=path, error=str(e))
            return False

    @staticmethod
    def get_disk_usage(path: str) -> Tuple[float, float, float]:
        target = path
        if os.path.isfile(target):
            target = os.path.dirname(target)
        if not os.path.exists(target):
            target = os.path.dirname(target) if os.path.dirname(target) else "."
        usage = shutil.disk_usage(target)
        return (
            usage.total / (1024 ** 3),
            usage.used / (1024 ** 3),
            usage.free / (1024 ** 3),
        )

    @staticmethod
    def get_directory_size(path: str) -> int:
        total = 0
        if not os.path.exists(path):
            return 0
        for dirpath, _, filenames in os.walk(path):
            for fn in filenames:
                fp = os.path.join(dirpath, fn)
                try:
                    total += os.path.getsize(fp)
                except OSError:
                    pass
        return total