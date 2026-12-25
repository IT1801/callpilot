"""A borrower is dialled only from 08:00 up to (not including) 19:00 in their own local time."""

from datetime import UTC, date, datetime

import pytest

from callpilot.collections.contact_rules import (
    Dial,
    Skip,
    SkipReason,
    eligibility,
    is_within_calling_hours,
    next_calling_window,
)
from callpilot.collections.models import CampaignBorrower, ContactHold, FinalState, HoldReason

IST = "Asia/Kolkata"
DUBAI = "Asia/Dubai"


def utc(hour: int, minute: int = 0, second: int = 0, day: int = 5) -> datetime:
    return datetime(2026, 1, day, hour, minute, second, tzinfo=UTC)


def borrower(timezone: str = IST, final_state: FinalState | None = None) -> CampaignBorrower:
    return CampaignBorrower(
        campaign_id="camp",
        row=2,
        customer_id="cust-aarav",
        loan_id="loan-1",
        overdue_paise=100_000,
        overdue_since=date(2025, 12, 1),
        timezone=timezone,
        final_state=final_state,
    )


def hold(reason: HoldReason = HoldReason.STOP_CALLING) -> ContactHold:
    return ContactHold(
        customer_id="cust-aarav",
        reason=reason,
        call_id="call-1",
        campaign_id="camp",
        created_at=utc(1),
    )


# 08:00 IST is 02:30 UTC and 19:00 IST is 13:30 UTC.


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (utc(2, 29), False),  # 07:59 IST
        (utc(2, 30), True),  # 08:00 IST
        (utc(13, 29, 59), True),  # 18:59:59 IST
        (utc(13, 30), False),  # 19:00 IST
        (utc(20, 0), False),
        (utc(0, 0), False),
    ],
)
def test_calling_hours_for_an_ist_borrower_start_at_08_00_and_stop_before_19_00(now, expected):
    assert is_within_calling_hours(now, IST) is expected


# 08:00 in Dubai (UTC+4) is 04:00 UTC and 19:00 is 15:00 UTC.


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (utc(3, 59), False),  # 07:59 Dubai
        (utc(4, 0), True),  # 08:00 Dubai
        (utc(14, 59), True),  # 18:59 Dubai
        (utc(15, 0), False),  # 19:00 Dubai
    ],
)
def test_calling_hours_are_checked_in_the_borrowers_own_timezone(now, expected):
    assert is_within_calling_hours(now, DUBAI) is expected


def test_the_same_moment_can_be_inside_the_hours_for_one_borrower_and_outside_for_another():
    now = utc(14, 0)  # 19:30 IST, 18:00 Dubai

    assert is_within_calling_hours(now, IST) is False
    assert is_within_calling_hours(now, DUBAI) is True


def test_a_naive_time_is_read_as_utc():
    naive = datetime(2026, 1, 5, 4, 0)

    assert is_within_calling_hours(naive, DUBAI) is True


# --- the next time dialling is allowed ---


def test_when_calling_is_allowed_now_the_next_window_is_now():
    assert next_calling_window(utc(5, 0), IST) == utc(5, 0)


def test_before_the_window_opens_the_next_window_is_todays_08_00():
    assert next_calling_window(utc(2, 29), IST) == utc(2, 30)


def test_after_the_window_closes_the_next_window_is_tomorrows_08_00():
    assert next_calling_window(utc(13, 30), IST) == utc(2, 30, day=6)


def test_the_next_window_is_worked_out_in_the_borrowers_timezone():
    assert next_calling_window(utc(15, 0), DUBAI) == utc(4, 0, day=6)


# --- eligibility ---


def test_a_borrower_inside_the_hours_is_dialled():
    assert eligibility(borrower(), None, utc(5, 0)) == Dial()


def test_a_borrower_outside_the_hours_is_skipped_with_the_reason_and_the_next_window():
    decision = eligibility(borrower(), None, utc(13, 30))

    assert decision == Skip(SkipReason.OUTSIDE_CALLING_HOURS, utc(2, 30, day=6))


def test_a_dubai_borrower_is_skipped_at_19_00_dubai_time_but_dialled_at_18_59():
    assert eligibility(borrower(DUBAI), None, utc(14, 59)) == Dial()
    assert isinstance(eligibility(borrower(DUBAI), None, utc(15, 0)), Skip)


@pytest.mark.parametrize("final_state", list(FinalState))
def test_a_borrower_with_a_final_state_is_never_dialled_even_inside_the_hours(final_state):
    decision = eligibility(borrower(final_state=final_state), None, utc(5, 0))

    assert decision == Skip(SkipReason.FINAL_OUTCOME)


@pytest.mark.parametrize(
    ("reason", "skip_reason"),
    [
        (HoldReason.DISPUTE, SkipReason.ON_HOLD_DISPUTE),
        (HoldReason.STOP_CALLING, SkipReason.ON_HOLD_STOP_CALLING),
    ],
)
def test_a_borrower_on_hold_is_not_dialled_and_the_hold_reason_is_shown(reason, skip_reason):
    assert eligibility(borrower(), hold(reason), utc(5, 0)) == Skip(skip_reason)


def test_a_final_state_is_reported_before_a_hold_and_a_hold_before_the_hours():
    assert eligibility(borrower(final_state=FinalState.OPTED_OUT), hold(), utc(20, 0)) == Skip(
        SkipReason.FINAL_OUTCOME
    )
    assert eligibility(borrower(), hold(), utc(20, 0)) == Skip(SkipReason.ON_HOLD_STOP_CALLING)


def test_a_skip_for_the_hours_reads_as_the_message_the_row_shows():
    from callpilot.collections.contact_rules import SKIP_LABELS

    assert SKIP_LABELS[SkipReason.OUTSIDE_CALLING_HOURS] == "Skipped: outside calling hours"
