"""What keeps a free site affordable: limits per visitor, per question and per day.

Every search and every answer Google writes is paid for. Three limits stop the bill from running away:
- a question makes at most CALLS_PER_QUESTION paid calls, however busy Google is
- one address can ask only so many questions a minute and cause only so many paid calls a day
- the whole site makes at most DAILY_SEARCH_LIMIT paid calls a day, counted across all servers

Days are UTC. Addresses stay in memory, are never written down, and are forgotten when unused.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import threading
import time
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, Optional, Set

logger = logging.getLogger(__name__)

CALLS_PER_QUESTION = 3
SECONDS_PER_QUESTION = 45  # Cloud Run cuts a request off at 60
# Set while a visitor's question is answered, to count each paid call against that visitor
on_paid_call: ContextVar[Optional[Callable[[], object]]] = ContextVar("on_paid_call", default=None)


class DailyLimitReached(RuntimeError):
    """The site has made all the paid calls it may make today."""


def utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def network(address: str) -> str:
    """One home or phone gets a whole block of IPv6 addresses, so count the block as one visitor."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:
        return str(ip.ipv4_mapped or ipaddress.ip_network((ip, 64), strict=False))
    return address


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter (zero PII persistence)."""

    SWEEP_EVERY = 1000

    def __init__(self, *, max_requests: int = 15, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def is_full(self, client_key: str, *, now: Optional[float] = None) -> bool:
        """True when the client has used up the limit. Does not count as another try."""
        cutoff = (time.monotonic() if now is None else now) - self.window_seconds
        with self._lock:
            return sum(1 for hit in self._hits.get(client_key, ()) if hit > cutoff) >= self.max_requests

    def allow(self, client_key: str, *, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            self._calls += 1
            if self._calls % self.SWEEP_EVERY == 0:  # forget addresses that stopped asking
                self._hits = {k: hits for k, hits in self._hits.items() if hits and hits[-1] > cutoff}
            bucket = self._hits.setdefault(client_key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                return False
            bucket.append(ts)
            return True


class DistinctPerDay:
    """How many different things one address may do in a day, such as vote as different people."""

    def __init__(self, limit: int, *, day: Callable[[], str] = utc_day) -> None:
        self.limit = limit
        self._day = day
        self._today = ""
        self._seen: Dict[str, Set[str]] = {}
        self._lock = threading.Lock()

    def allow(self, client_key: str, thing: str) -> bool:
        with self._lock:
            today = self._day()
            if today != self._today:
                self._today, self._seen = today, {}
            seen = self._seen.setdefault(client_key, set())
            if thing in seen:
                return True
            if len(seen) >= self.limit:
                return False
            seen.add(thing)
            return True


class DailyCalls:
    """The whole site's paid calls for one day.

    Servers come and go, so the count lives in the private feedback bucket. A server takes one call
    at a time from it, and larger blocks only while it is busy: a server that stops loses the calls
    it took and did not use, and on a quiet day that must not use up the limit.

    When the bucket can't be reached, a server may make a tenth of the limit on its own, and adds
    those calls to the count once it can. Each server that starts during an outage gets that tenth,
    so the total is a firm limit only while storage works.
    """

    BLOCK = 16
    BUSY_SECONDS = 10

    def __init__(self, limit: int, backend: Any, *, day: Callable[[], str] = utc_day) -> None:
        self.limit = limit
        self.backend = backend
        self._day = day
        self._lock = threading.Lock()
        self._today = ""
        self._left = 0  # taken from the shared count, not used yet
        self._block = 1
        self._reserved_at = float("-inf")
        self._own = 0  # calls made on this server's own share
        self._owed = 0  # of those, the ones not in the shared count yet
        self._started = ""  # the day whose count exists for certain
        self._spent = False
        self._retry_at = 0.0

    def take(self) -> None:
        """Count one paid call. Raises DailyLimitReached when none are left today."""
        with self._lock:
            today = self._day()
            if today != self._today:
                self._today, self._left, self._own, self._owed, self._spent, self._retry_at = today, 0, 0, 0, False, 0.0
            if self._left == 0 and not self._spent and time.monotonic() >= self._retry_at:
                self._reserve(today)
            if self._left > 0:
                self._left -= 1
                return
            if not self._spent and self._own < max(1, self.limit // 10):
                self._own += 1
                self._owed += 1
                return
            raise DailyLimitReached

    def _reserve(self, today: str) -> None:
        taken = 0
        now = time.monotonic()
        busy = now - self._reserved_at < self.BUSY_SECONDS
        self._block = min(self.BLOCK, self._block * 2) if busy else 1

        def change(raw: str) -> str:
            nonlocal taken
            used = int(json.loads(raw)["calls"]) + self._owed
            taken = max(0, min(self._block, self.limit - used))
            return json.dumps({"calls": used + taken})

        try:
            if self._started != today:
                self.backend.create(today, json.dumps({"calls": 0}))
                self._started = today
            if self.backend.update(today, change) is None:
                raise ValueError("The daily count is missing.")
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, the server's own share applies
            logger.error("Daily call count unavailable: %s", type(exc).__name__)
            self._retry_at = time.monotonic() + 60
            return
        self._left, self._spent, self._owed, self._reserved_at = taken, taken == 0, 0, now
        self._own = 0


class QuestionCalls:
    """The paid calls and the time one question may use, across every retry."""

    def __init__(
        self,
        daily: Optional[DailyCalls] = None,
        *,
        calls: int = CALLS_PER_QUESTION,
        seconds: float = SECONDS_PER_QUESTION,
    ) -> None:
        self.daily = daily
        self.left = calls
        self._ends = time.monotonic() + seconds

    def seconds_left(self) -> float:
        return self._ends - time.monotonic()

    def can_call(self, wait: float = 0) -> bool:
        """True when another call fits, with a few seconds for Google to answer."""
        return self.left > 0 and self.seconds_left() > wait + 5

    def take(self) -> None:
        if self.daily is not None:
            self.daily.take()
        if count := on_paid_call.get():
            count()
        self.left -= 1
