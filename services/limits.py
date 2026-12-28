"""A limit per person, so one account can't use up everyone's quota or budget."""

import time
from collections import defaultdict, deque
from collections.abc import Callable


class HourlyLimit:
    """At most `per_hour` requests per person.

    Held in memory: right only while the app runs as one copy (max_replicas = 1). With more
    copies, count in a shared store or at an API gateway.
    """

    def __init__(self, per_hour: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._per_hour, self._clock = per_hour, clock
        self._used: defaultdict[str, deque[float]] = defaultdict(deque)

    def allow(self, oid: str) -> bool:
        now, used = self._clock(), self._used[oid]
        while used and now - used[0] >= 3600:
            used.popleft()
        if len(used) >= self._per_hour:
            return False
        used.append(now)
        return True
