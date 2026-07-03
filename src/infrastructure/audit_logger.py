import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import structlog


class AuditLogger:

    def __init__(
        self,
        module: str = "avv2",
        log_level: str = "INFO",
        audit_log_dir: Optional[str] = None,
        audit_retention_days: int = 90,
    ) -> None:
        self._module = module
        self._audit_log_dir = audit_log_dir
        self._audit_retention_days = audit_retention_days
        self._level = getattr(logging, log_level.upper(), logging.INFO)
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.JSONRenderer(ensure_ascii=False),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(self._level),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )
        self._logger = structlog.get_logger(module)

    def _build_event(
        self,
        event: str,
        level: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "module": self._module,
            "level": level,
            "event": event,
        }
        if correlation_id is not None:
            record["correlation_id"] = correlation_id
        if details is not None:
            record["details"] = details
        return record

    def info(
        self,
        event: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._logger.info(event, correlation_id=correlation_id, details=details)
        self._persist(event, "INFO", correlation_id, details)

    def warning(
        self,
        event: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._logger.warning(event, correlation_id=correlation_id, details=details)
        self._persist(event, "WARNING", correlation_id, details)

    def error(
        self,
        event: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._logger.error(event, correlation_id=correlation_id, details=details)
        self._persist(event, "ERROR", correlation_id, details)

    def critical(
        self,
        event: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._logger.critical(event, correlation_id=correlation_id, details=details)
        self._persist(event, "CRITICAL", correlation_id, details)

    def debug(
        self,
        event: str,
        correlation_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._logger.debug(event, correlation_id=correlation_id, details=details)

    def _persist(
        self,
        event: str,
        level: str,
        correlation_id: Optional[str],
        details: Optional[Dict[str, Any]],
    ) -> None:
        if self._audit_log_dir is None:
            return
        if level in ("DEBUG", "INFO"):
            return
        record = self._build_event(event, level, correlation_id, details)
        from src.infrastructure.persistence import PersistenceStore
        if not hasattr(self, "_persistence"):
            self._persistence = PersistenceStore(
                audit_log_dir=self._audit_log_dir,
                audit_retention_days=self._audit_retention_days,
            )
        self._persistence.append_audit_log(record)