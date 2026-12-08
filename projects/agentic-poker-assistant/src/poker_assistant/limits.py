"""Hosted service-wide limits (DESIGN_HOSTED 6): the per-minute sliding window shared by `POST /chat` and `POST /session`.

One lock, injectable clock, all state in process RAM (max instances is 1). The one-at-a-time rule is the service lock taken
without waiting (see `Service`); the daily budget belongs to increment H3.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable

WINDOW_S = 60.0
MAX_PER_WINDOW = 30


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
