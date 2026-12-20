import hashlib
import math
from collections import defaultdict, deque
from datetime import datetime, timedelta

from callpilot.clock import Clock, as_utc

MAX_FAILURES_PER_EMAIL = 5
MAX_FAILURES_PER_ADDRESS = 20
FAILURE_WINDOW = timedelta(minutes=15)


def email_fingerprint(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12]


class SignInThrottle:
    """Counts recent failed sign-ins per email and per client address, in memory."""

    def __init__(
        self,
        clock: Clock,
        max_email_failures: int = MAX_FAILURES_PER_EMAIL,
        max_address_failures: int = MAX_FAILURES_PER_ADDRESS,
        window: timedelta = FAILURE_WINDOW,
    ):
        self._clock = clock
        self._limits = {"email": max_email_failures, "address": max_address_failures}
        self._window = window
        self._failures: dict[tuple[str, str], deque[datetime]] = defaultdict(deque)

    def is_blocked(self, email: str, client_address: str) -> bool:
        return self.retry_after_seconds(email, client_address) > 0

    def retry_after_seconds(self, email: str, client_address: str) -> int:
        waits = [self._seconds_until_unblocked(key) for key in self._keys(email, client_address)]
        return max(waits)

    def record_failure(self, email: str, client_address: str) -> None:
        now = as_utc(self._clock())
        for key in self._keys(email, client_address):
            self._failures[key].append(now)

    def reset_email(self, email: str) -> None:
        self._failures.pop(("email", email_fingerprint(email)), None)

    def _recent_failure_count(self, key: tuple[str, str]) -> int:
        failures = self._failures.get(key)
        if failures is None:
            return 0
        cutoff = as_utc(self._clock()) - self._window
        while failures and failures[0] <= cutoff:
            failures.popleft()
        if not failures:
            self._failures.pop(key, None)
        return len(failures)

    def _seconds_until_unblocked(self, key: tuple[str, str]) -> int:
        count = self._recent_failure_count(key)
        limit = self._limits[key[0]]
        if count < limit:
            return 0
        oldest_counted = self._failures[key][count - limit]
        remaining = oldest_counted + self._window - as_utc(self._clock())
        return max(1, math.ceil(remaining.total_seconds()))

    @staticmethod
    def _keys(email: str, client_address: str) -> list[tuple[str, str]]:
        return [("email", email_fingerprint(email)), ("address", client_address)]
