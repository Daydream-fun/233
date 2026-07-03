from __future__ import annotations

from enum import Enum
from dataclasses import dataclass

import pytest

from src.layer1_ingestion.okx_error_classifier import (
    ErrorCategory,
    RetryPolicy,
    OKXErrorCodeClassifier,
)


class TestErrorCategory:
    def test_categories_exist(self):
        assert ErrorCategory.SYSTEM.value == "system"
        assert ErrorCategory.REQUEST.value == "request"
        assert ErrorCategory.BUSINESS.value == "business"
        assert ErrorCategory.UNKNOWN.value == "unknown"


class TestRetryPolicy:
    def test_default_policy(self):
        policy = RetryPolicy(max_retries=3, backoff_delays=(1.0, 2.0, 4.0), trigger_risk_check=False)
        assert policy.max_retries == 3
        assert len(policy.backoff_delays) == 3


class TestOKXErrorCodeClassifier:
    def test_5xxxx_system_error(self):
        cat = OKXErrorCodeClassifier.classify("51001")
        assert cat == ErrorCategory.SYSTEM

    def test_50001_system_error(self):
        cat = OKXErrorCodeClassifier.classify("50001")
        assert cat == ErrorCategory.SYSTEM

    def test_3xxxx_request_error(self):
        cat = OKXErrorCodeClassifier.classify("30001")
        assert cat == ErrorCategory.REQUEST

    def test_350012_request_error(self):
        cat = OKXErrorCodeClassifier.classify("350012")
        assert cat == ErrorCategory.REQUEST

    def test_1xxxx_business_error(self):
        cat = OKXErrorCodeClassifier.classify("10001")
        assert cat == ErrorCategory.BUSINESS

    def test_160001_business_error(self):
        cat = OKXErrorCodeClassifier.classify("160001")
        assert cat == ErrorCategory.BUSINESS

    def test_unknown_error_code(self):
        cat = OKXErrorCodeClassifier.classify("99999")
        assert cat == ErrorCategory.UNKNOWN

    def test_empty_error_code(self):
        cat = OKXErrorCodeClassifier.classify("")
        assert cat == ErrorCategory.UNKNOWN

    def test_non_numeric_error_code(self):
        cat = OKXErrorCodeClassifier.classify("abc")
        assert cat == ErrorCategory.UNKNOWN

    def test_system_retry_policy(self):
        policy = OKXErrorCodeClassifier.get_retry_policy(ErrorCategory.SYSTEM)
        assert policy.max_retries == 3
        assert policy.backoff_delays == (1.0, 2.0, 4.0)
        assert policy.trigger_risk_check is False

    def test_request_no_retry(self):
        policy = OKXErrorCodeClassifier.get_retry_policy(ErrorCategory.REQUEST)
        assert policy.max_retries == 0
        assert policy.trigger_risk_check is False

    def test_business_triggers_risk_check(self):
        policy = OKXErrorCodeClassifier.get_retry_policy(ErrorCategory.BUSINESS)
        assert policy.max_retries == 0
        assert policy.trigger_risk_check is True

    def test_unknown_no_retry_no_risk(self):
        policy = OKXErrorCodeClassifier.get_retry_policy(ErrorCategory.UNKNOWN)
        assert policy.max_retries == 0
        assert policy.trigger_risk_check is False

    def test_specific_okx_codes(self):
        assert OKXErrorCodeClassifier.classify("51001") == ErrorCategory.SYSTEM
        assert OKXErrorCodeClassifier.classify("51002") == ErrorCategory.SYSTEM
        assert OKXErrorCodeClassifier.classify("51003") == ErrorCategory.SYSTEM
        assert OKXErrorCodeClassifier.classify("30001") == ErrorCategory.REQUEST
        assert OKXErrorCodeClassifier.classify("30002") == ErrorCategory.REQUEST
        assert OKXErrorCodeClassifier.classify("30003") == ErrorCategory.REQUEST
        assert OKXErrorCodeClassifier.classify("10001") == ErrorCategory.BUSINESS
        assert OKXErrorCodeClassifier.classify("160001") == ErrorCategory.BUSINESS