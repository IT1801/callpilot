from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def to_ist_iso(moment: datetime) -> str:
    return as_utc(moment).astimezone(IST).isoformat(timespec="seconds")


def shifted(clock: Clock, minutes: int) -> Clock:
    offset = timedelta(minutes=minutes)
    return lambda: clock() + offset


def ist_date(moment: datetime) -> date:
    return as_utc(moment).astimezone(IST).date()
