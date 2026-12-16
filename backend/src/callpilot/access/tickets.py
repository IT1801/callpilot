import secrets
from datetime import datetime, timedelta

from callpilot.clock import Clock, as_utc

DEFAULT_TICKET_TTL_SECONDS = 30


class TicketStore:
    def __init__(self, clock: Clock, ttl_seconds: int = DEFAULT_TICKET_TTL_SECONDS):
        self._clock = clock
        self._ttl = timedelta(seconds=ttl_seconds)
        self._pending: dict[str, tuple[str, datetime]] = {}

    def issue(self, subject: str) -> str:
        self._discard_expired()
        ticket = secrets.token_urlsafe(24)
        self._pending[ticket] = (subject, as_utc(self._clock()) + self._ttl)
        return ticket

    def redeem(self, ticket: str) -> str | None:
        entry = self._pending.pop(ticket, None)
        if entry is None:
            return None
        subject, expires_at = entry
        return subject if expires_at > as_utc(self._clock()) else None

    def _discard_expired(self) -> None:
        now = as_utc(self._clock())
        self._pending = {t: entry for t, entry in self._pending.items() if entry[1] > now}
