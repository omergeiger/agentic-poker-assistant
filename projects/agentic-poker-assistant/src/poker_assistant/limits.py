"""Hosted service-wide limits (DESIGN_HOSTED 6): the per-minute sliding window shared by `POST /chat` and `POST /session`, and
the UTC-day cost budget.

One lock per object, injectable clocks, all state in process RAM (max instances is 1). The one-at-a-time rule is the service
lock taken without waiting (see `Service`). These are SOFT limits: the counters reset when the instance restarts (scale to
zero, new revision, crash), so "daily" means "per instance lifetime within a UTC day"; the hard ceiling is the Anthropic
workspace spend limit set in the Console (DESIGN_HOSTED 6, 8.2).
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable

WINDOW_S = 60.0
MAX_PER_WINDOW = 30
DAY_S = 86400


class SlidingWindow:
    def __init__(self, limit: int = MAX_PER_WINDOW, window_s: float = WINDOW_S, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window_s, self._clock = limit, window_s, clock
        self._hits: deque[float] = deque()
        self._lock = threading.Lock()

    def admit(self) -> int | None:
        """Record one request and return None, or return the whole seconds until the oldest hit leaves the window (not recorded)."""
        with self._lock:
            now = self._clock()
            while self._hits and now - self._hits[0] >= self.window_s:
                self._hits.popleft()
            if len(self._hits) >= self.limit:
                return max(1, math.ceil(self.window_s - (now - self._hits[0])))
            self._hits.append(now)
            return None


class DailyBudget:
    """Service-wide cost per UTC day (DESIGN_HOSTED 6): a question is admitted while `used < limit_usd`, the answer's actual
    cost is added afterwards, so the overshoot is at most one question. The counter restarts at 0 on a new UTC day."""

    def __init__(self, limit_usd: float, clock: Callable[[], float] = time.time):
        self.limit_usd, self._clock = limit_usd, clock          # `clock` is wall time (epoch seconds), not monotonic
        self._day = self._today()
        self._used = 0.0
        self._lock = threading.Lock()

    def _today(self) -> int:
        return int(self._clock() // DAY_S)

    def _roll(self) -> None:
        if self._today() != self._day:
            self._day, self._used = self._today(), 0.0

    @property
    def used(self) -> float:
        with self._lock:
            self._roll()
            return self._used

    def admit(self) -> int | None:
        """None while `used < limit_usd`, else the whole seconds to the next UTC midnight (nothing is recorded)."""
        with self._lock:
            self._roll()
            if self._used < self.limit_usd:
                return None
            return max(1, math.ceil((self._day + 1) * DAY_S - self._clock()))

    def add(self, cost_usd: float) -> None:
        """Record an answer's actual cost (refusals, redirects and canned replies cost 0)."""
        if not cost_usd or cost_usd < 0 or not math.isfinite(cost_usd):
            return
        with self._lock:
            self._roll()
            self._used += cost_usd
