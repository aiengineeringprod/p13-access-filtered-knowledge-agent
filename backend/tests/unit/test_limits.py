"""Sliding-window run limit: quota, window expiry and per-caller isolation."""

import pytest

from app.contracts import DomainError
from app.limits import RunLimiter


def test_quota_is_enforced_within_the_window_and_refused_with_429():
    limiter = RunLimiter(per_minute=2)
    limiter.check("ana", now=0.0)
    limiter.check("ana", now=1.0)
    with pytest.raises(DomainError) as raised:
        limiter.check("ana", now=2.0)
    assert raised.value.status == 429 and raised.value.code == "RATE_LIMITED"


def test_quota_recovers_once_the_window_has_passed():
    limiter = RunLimiter(per_minute=1, window_seconds=60)
    limiter.check("ana", now=0.0)
    limiter.check("ana", now=60.0)  # boundary: exactly one window later is allowed again


def test_one_callers_quota_does_not_consume_another_callers_runs():
    limiter = RunLimiter(per_minute=1)
    limiter.check("ana", now=0.0)
    limiter.check("ben", now=0.0)
