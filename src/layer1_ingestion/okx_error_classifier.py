from __future__ import annotations

from enum import Enum
from dataclasses import dataclass
from typing import Tuple


class ErrorCategory(str, Enum):
    SYSTEM = "system"
    REQUEST = "request"
    BUSINESS = "business"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int
    backoff_delays: Tuple[float, ...]
    trigger_risk_check: bool


_SYSTEM_RETRY = RetryPolicy(max_retries=3, backoff_delays=(1.0, 2.0, 4.0), trigger_risk_check=False)
_REQUEST_NO_RETRY = RetryPolicy(max_retries=0, backoff_delays=(), trigger_risk_check=False)
_BUSINESS_NO_RETRY = RetryPolicy(max_retries=0, backoff_delays=(), trigger_risk_check=True)
_UNKNOWN_NO_RETRY = RetryPolicy(max_retries=0, backoff_delays=(), trigger_risk_check=False)

_OKX_CODE_RANGES = {
    ErrorCategory.SYSTEM: ("5",),
    ErrorCategory.REQUEST: ("3",),
    ErrorCategory.BUSINESS: ("1",),
}

_POLICY_MAP = {
    ErrorCategory.SYSTEM: _SYSTEM_RETRY,
    ErrorCategory.REQUEST: _REQUEST_NO_RETRY,
    ErrorCategory.BUSINESS: _BUSINESS_NO_RETRY,
    ErrorCategory.UNKNOWN: _UNKNOWN_NO_RETRY,
}


class OKXErrorCodeClassifier:

    @staticmethod
    def classify(error_code: str) -> ErrorCategory:
        if not error_code or not error_code[0].isdigit():
            return ErrorCategory.UNKNOWN
        first_char = error_code[0]
        for category, prefixes in _OKX_CODE_RANGES.items():
            if first_char in prefixes:
                return category
        return ErrorCategory.UNKNOWN

    @staticmethod
    def get_retry_policy(category: ErrorCategory) -> RetryPolicy:
        return _POLICY_MAP.get(category, _UNKNOWN_NO_RETRY)