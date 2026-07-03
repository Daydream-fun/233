import json
import os
from typing import List, Optional, Tuple

from src.ml_training.infrastructure.structured_logger import setup_logger
from src.ml_training.models.rolling_etl_models import DegradationEvent, DegradationReason

logger = setup_logger(__name__)


class DegradationEventStore:
    def __init__(self, degradation_file: str = "degradation_events.json"):
        self._degradation_file = degradation_file

    def record_event(self, event: DegradationEvent) -> None:
        events = self._load_events()
        events.append(event)
        self._save_events(events)
        logger.info(
            "degradation_event_recorded",
            reason=event.reason.value,
            affected_months=list(event.affected_months),
            fallback_source=event.fallback_source,
        )

    def query_events(
        self, start_month: Optional[str] = None, end_month: Optional[str] = None
    ) -> List[DegradationEvent]:
        events = self._load_events()
        if start_month is None and end_month is None:
            return events
        filtered = []
        for event in events:
            for m in event.affected_months:
                if start_month is not None and m < start_month:
                    continue
                if end_month is not None and m > end_month:
                    continue
                filtered.append(event)
                break
        return filtered

    def _load_events(self) -> List[DegradationEvent]:
        if not os.path.exists(self._degradation_file):
            return []
        try:
            with open(self._degradation_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            events = []
            for item in data:
                events.append(
                    DegradationEvent(
                        trigger_time=item["trigger_time"],
                        reason=DegradationReason(item["reason"]),
                        affected_months=tuple(item["affected_months"]),
                        fallback_source=item["fallback_source"],
                        details=item.get("details"),
                    )
                )
            return events
        except Exception as e:
            logger.error("degradation_load_failed", error=str(e))
            return []

    def _save_events(self, events: List[DegradationEvent]) -> None:
        data = []
        for event in events:
            data.append(
                {
                    "trigger_time": event.trigger_time,
                    "reason": event.reason.value,
                    "affected_months": list(event.affected_months),
                    "fallback_source": event.fallback_source,
                    "details": event.details,
                }
            )
        tmp_path = self._degradation_file + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self._degradation_file)