"""Per-caller sliding-window rate limit for agent runs. In-process, so it is per replica."""

import time
from collections import deque

from .contracts import DomainError


class RunLimiter:
    def __init__(self, per_minute: int, window_seconds: float = 60.0) -> None:
        self.per_minute = per_minute
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window:
            hits.popleft()
        if len(hits) >= self.per_minute:
            raise DomainError(429, "RATE_LIMITED", f"More than {self.per_minute} agent runs per minute; retry later")
        hits.append(now)
