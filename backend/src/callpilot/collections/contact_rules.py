from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from callpilot.clock import IST, as_utc, ist_date
from callpilot.collections.models import CampaignBorrower, ContactHold, HoldReason

CALLING_HOURS_START = time(8, 0)
CALLING_HOURS_END = time(19, 0)
DAILY_ATTEMPTS = 1
WEEKLY_ATTEMPTS = 3
WEEKLY_WINDOW = timedelta(days=7)


class SkipReason(StrEnum):
    FINAL_OUTCOME = "final_outcome"
    ON_HOLD_DISPUTE = "on_hold_dispute"
    ON_HOLD_STOP_CALLING = "on_hold_stop_calling"
    OUTSIDE_CALLING_HOURS = "outside_calling_hours"
    DAILY_LIMIT = "daily_limit"
    WEEKLY_LIMIT = "weekly_limit"


SKIP_LABELS = {
    SkipReason.FINAL_OUTCOME: "Skipped: already has a final outcome",
    SkipReason.ON_HOLD_DISPUTE: "Skipped: on hold (dispute)",
    SkipReason.ON_HOLD_STOP_CALLING: "Skipped: on hold (stop calling)",
    SkipReason.OUTSIDE_CALLING_HOURS: "Skipped: outside calling hours",
    SkipReason.DAILY_LIMIT: "Skipped: daily limit reached",
    SkipReason.WEEKLY_LIMIT: "Skipped: weekly limit reached",
}
HOLD_SKIP_REASONS = {
    HoldReason.DISPUTE: SkipReason.ON_HOLD_DISPUTE,
    HoldReason.STOP_CALLING: SkipReason.ON_HOLD_STOP_CALLING,
}


class CapStatus(StrEnum):
    ALLOWED = "allowed"
    DAILY_LIMIT = "daily_limit"
    WEEKLY_LIMIT = "weekly_limit"


@dataclass(frozen=True)
class CapCheck:
    status: CapStatus
    next_eligible_at: datetime | None = None


@dataclass(frozen=True)
class Dial:
    pass


@dataclass(frozen=True)
class Skip:
    reason: SkipReason
    next_eligible_at: datetime | None = None


def is_within_calling_hours(now_utc: datetime, timezone_name: str) -> bool:
    local_time = as_utc(now_utc).astimezone(ZoneInfo(timezone_name)).time()
    return CALLING_HOURS_START <= local_time < CALLING_HOURS_END


def next_calling_window(now_utc: datetime, timezone_name: str) -> datetime:
    """The earliest moment, now or later, at which calling is allowed."""
    if is_within_calling_hours(now_utc, timezone_name):
        return as_utc(now_utc)
    zone = ZoneInfo(timezone_name)
    local_now = as_utc(now_utc).astimezone(zone)
    opening_day = local_now.date()
    if local_now.time() >= CALLING_HOURS_END:
        opening_day += timedelta(days=1)
    return datetime.combine(opening_day, CALLING_HOURS_START, tzinfo=zone).astimezone(UTC)


def cap_check(attempt_times_utc: Sequence[datetime], now_utc: datetime) -> CapCheck:
    """The attempts are the borrower's, from every campaign and with any outcome."""
    now = as_utc(now_utc)
    times = sorted((as_utc(moment) for moment in attempt_times_utc), reverse=True)
    daily_release = _daily_release(times, now)
    weekly_release = _weekly_release(times, now)
    if daily_release is None and weekly_release is None:
        return CapCheck(CapStatus.ALLOWED)
    if weekly_release is not None and (daily_release is None or weekly_release > daily_release):
        return CapCheck(CapStatus.WEEKLY_LIMIT, weekly_release)
    return CapCheck(CapStatus.DAILY_LIMIT, daily_release)


def _daily_release(times: list[datetime], now: datetime) -> datetime | None:
    today = ist_date(now)
    if sum(1 for moment in times if ist_date(moment) == today) < DAILY_ATTEMPTS:
        return None
    next_midnight = datetime.combine(today + timedelta(days=1), time(0, 0), tzinfo=IST)
    return next_midnight.astimezone(UTC)


def _weekly_release(times: list[datetime], now: datetime) -> datetime | None:
    in_window = [moment for moment in times if moment > now - WEEKLY_WINDOW]
    if len(in_window) < WEEKLY_ATTEMPTS:
        return None
    return in_window[WEEKLY_ATTEMPTS - 1] + WEEKLY_WINDOW


def eligibility(
    borrower: CampaignBorrower,
    hold: ContactHold | None,
    now_utc: datetime,
    attempt_times_utc: Sequence[datetime] = (),
) -> Dial | Skip:
    if borrower.final_state is not None:
        return Skip(SkipReason.FINAL_OUTCOME)
    if hold is not None:
        return Skip(HOLD_SKIP_REASONS[hold.reason])
    cap = cap_check(attempt_times_utc, now_utc)
    if cap.status is not CapStatus.ALLOWED:
        return Skip(
            SkipReason(cap.status.value),
            next_calling_window(cap.next_eligible_at, borrower.timezone),
        )
    if not is_within_calling_hours(now_utc, borrower.timezone):
        return Skip(
            SkipReason.OUTSIDE_CALLING_HOURS, next_calling_window(now_utc, borrower.timezone)
        )
    return Dial()
