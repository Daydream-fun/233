import json
import os
from typing import List, Optional, Tuple

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rolling_etl_models import ETLProgress

logger = setup_logger(__name__)


class ETLProgressStore:
    def __init__(self, progress_file: str = "etl_progress.json"):
        self._progress_file = progress_file

    def load_progress(self) -> ETLProgress:
        if not os.path.exists(self._progress_file):
            return ETLProgress()
        try:
            with open(self._progress_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            completed = tuple(data.get("completed_months", []))
            failed = tuple(data.get("failed_months", []))
            last = data.get("last_successful_month")
            return ETLProgress(
                completed_months=completed,
                failed_months=failed,
                last_successful_month=last,
            )
        except Exception as e:
            logger.error("progress_load_failed", error=str(e))
            return ETLProgress()

    def record_month_success(self, month: str) -> None:
        progress = self.load_progress()
        completed = list(progress.completed_months)
        if month not in completed:
            completed.append(month)
            completed.sort()
        new_progress = ETLProgress(
            completed_months=tuple(completed),
            failed_months=progress.failed_months,
            last_successful_month=month,
        )
        self._save_progress(new_progress)
        logger.info("month_success_recorded", month=month)

    def record_month_failure(self, month: str) -> None:
        progress = self.load_progress()
        failed = list(progress.failed_months)
        if month not in failed:
            failed.append(month)
            failed.sort()
        new_progress = ETLProgress(
            completed_months=progress.completed_months,
            failed_months=tuple(failed),
            last_successful_month=progress.last_successful_month,
        )
        self._save_progress(new_progress)
        logger.info("month_failure_recorded", month=month)

    def get_last_successful_month(self) -> Optional[str]:
        progress = self.load_progress()
        return progress.last_successful_month

    def get_completed_months(self) -> List[str]:
        progress = self.load_progress()
        return list(progress.completed_months)

    def _save_progress(self, progress: ETLProgress) -> None:
        data = {
            "completed_months": list(progress.completed_months),
            "failed_months": list(progress.failed_months),
            "last_successful_month": progress.last_successful_month,
        }
        tmp_path = self._progress_file + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self._progress_file)