"""Per-user rate limits ("Non-functional"; maintainer, 2026-12-04): a token bucket per
contributor and action, in the process. With up to two instances the limit is per
instance, so approximate, which is enough to stop a runaway client."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .errors import LabelerError


class TooMany(LabelerError):
    status = 429


@dataclass(frozen=True)
class Rate:
    per_second: float
    burst: int


# Saves: 10 a second, bursts of 30. Claims: 1 a second, bursts of 3 (maintainer,
# 2026-12-04), so "next page" right after a claim refused with a 409 isn't refused again.
SAVES, CLAIMS = Rate(10, 30), Rate(1, 3)


class Limiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, int], tuple[float, float]] = {}  # tokens, at

    def take(self, action: str, who: int, rate: Rate) -> None:
        """Spend a token, or raise TooMany (429) when the bucket is empty."""
        now = self._clock()
        with self._lock:
            tokens, at = self._buckets.get((action, who), (float(rate.burst), now))
            tokens = min(rate.burst, tokens + (now - at) * rate.per_second)
            if tokens < 1:
                self._buckets[(action, who)] = (tokens, now)
                raise TooMany(f"too many {action}s: slow down")
            self._buckets[(action, who)] = (tokens - 1, now)
