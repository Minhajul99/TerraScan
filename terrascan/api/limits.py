"""Request rate per user (spec §12, §15.3).

Counted in the memory of one API process. With several replicas, each has its own count.
The limits on jobs are counted in the database (terrascan/api/jobs.py).
"""

import time
from collections import deque
from collections.abc import Callable
from threading import Lock

WINDOW_S = 60.0


class RateLimiter:
    """At most `limit` requests per user in any 60 seconds."""

    def __init__(self, limit: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit = limit
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}
        self._cleaned = clock()
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._seen)

    def allow(self, user: str) -> bool:
        now = self._clock()
        with self._lock:
            if now - self._cleaned > WINDOW_S:
                self._cleaned = now
                self._seen = {u: q for u, q in self._seen.items() if q[-1] > now - WINDOW_S}
            queue = self._seen.setdefault(user, deque())
            while queue and queue[0] <= now - WINDOW_S:
                queue.popleft()
            if len(queue) >= self._limit:
                return False
            queue.append(now)
            return True
