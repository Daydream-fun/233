import os
import shutil
from typing import Optional

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.infrastructure.disk_monitor import DiskMonitor

logger = setup_logger(__name__)


class SandboxDestroyer:
    @staticmethod
    def destroy_sandbox(local_path: str, raw_data_dir: Optional[str] = None) -> int:
        freed_bytes = 0
        tmp_dir = raw_data_dir or os.path.dirname(local_path)

        logger.info("sandbox_destroy_start", target=local_path)

        try:
            if os.path.exists(local_path):
                freed_bytes += os.path.getsize(local_path)
                os.remove(local_path)
                logger.info("csv_gz_removed", path=local_path)
        except OSError as e:
            logger.error("csv_gz_remove_failed", path=local_path, error=str(e))

        try:
            if os.path.exists(tmp_dir):
                for entry in os.listdir(tmp_dir):
                    entry_path = os.path.join(tmp_dir, entry)
                    try:
                        if os.path.isdir(entry_path):
                            freed_bytes += DiskMonitor.get_directory_size(entry_path)
                            shutil.rmtree(entry_path)
                            logger.info("subdir_removed", path=entry_path)
                        elif os.path.isfile(entry_path):
                            freed_bytes += os.path.getsize(entry_path)
                            os.remove(entry_path)
                            logger.info("file_removed", path=entry_path)
                    except OSError as e:
                        logger.error("entry_remove_failed", path=entry_path, error=str(e))
        except OSError as e:
            logger.error("tmp_dir_cleanup_failed", path=tmp_dir, error=str(e))

        remaining = []
        try:
            if os.path.exists(tmp_dir):
                remaining = os.listdir(tmp_dir)
        except OSError:
            pass

        if remaining:
            logger.error("sandbox_not_empty_after_destroy", remaining=remaining)
            for entry in remaining:
                entry_path = os.path.join(tmp_dir, entry)
                try:
                    if os.path.isdir(entry_path):
                        shutil.rmtree(entry_path)
                    else:
                        os.remove(entry_path)
                except OSError as e:
                    logger.error("second_cleanup_failed", path=entry_path, error=str(e))

        logger.info(
            "sandbox_destroy_complete",
            freed_mb=round(freed_bytes / (1024 ** 2), 2),
        )
        return freed_bytes