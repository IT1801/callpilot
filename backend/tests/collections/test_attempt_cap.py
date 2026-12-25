"""One attempt a day (IST) and three in any 7 days, from every campaign, whatever the outcome."""

from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts, campaigns
from callpilot.collections.contact_rules import (
    SKIP_LABELS,
    CapCheck,
    CapStatus,
    Dial,
    Skip,
    SkipReason,
    cap_check,
    eligibility,
)
from callpilot.collections.models import CampaignBorrower, FinalState
from callpilot.conversation.outbound import AttemptOutcome
from tests.collections_support import AARAV_ROW, borrower_file
from tests.support import FakeClock

IST_MIDNIGHT = datetime(2026, 12, 30, 18, 30, tzinfo=UTC)
"""00:00 IST on 31 December, the moment today's daily limit lifts."""
NOW = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
"""15:30 IST on 30 December, inside calling hours."""


def ago(**delta: float) -> datetime:
    return NOW - timedelta(**delta)


def borrower(timezone: str = "Asia/Kolkata", final_state: FinalState | None = None):
    return CampaignBorrower(
        campaign_id="camp",
        row=2,
        customer_id="cust-aarav",
        loan_id="loan-1",
        overdue_paise=100_000,
        overdue_since=date(2026, 11, 1),
        timezone=timezone,
        final_state=final_state,
    )


# --- nothing used up ---


def test_a_borrower_with_no_attempts_is_allowed_and_has_no_release_time():
    assert cap_check([], NOW) == CapCheck(CapStatus.ALLOWED, None)


def test_two_attempts_on_two_earlier_days_leave_the_borrower_allowed():
    assert cap_check([ago(days=1), ago(days=2)], NOW).status is CapStatus.ALLOWED


# --- daily ---


def test_an_attempt_earlier_today_in_ist_is_the_daily_limit_until_the_next_ist_midnight():
    earlier_today = datetime(2026, 12, 30, 4, 0, tzinfo=UTC)  # 09:30 IST

    assert cap_check([earlier_today], NOW) == CapCheck(CapStatus.DAILY_LIMIT, IST_MIDNIGHT)


def test_an_attempt_at_23_59_ist_blocks_until_00_00_ist_and_not_a_moment_longer():
    last_minute_of_the_day = datetime(2026, 12, 30, 18, 29, tzinfo=UTC)  # 23:59 IST
    just_before_midnight = datetime(2026, 12, 30, 18, 29, 59, tzinfo=UTC)

    assert cap_check([last_minute_of_the_day], just_before_midnight).status is CapStatus.DAILY_LIMIT
    assert cap_check([last_minute_of_the_day], IST_MIDNIGHT) == CapCheck(CapStatus.ALLOWED)


def test_an_attempt_at_00_00_ist_counts_for_that_ist_day_even_though_it_is_still_yesterday_in_utc():
    start_of_ist_day = datetime(2026, 12, 29, 18, 30, tzinfo=UTC)  # 00:00 IST on 30 December

    assert cap_check([start_of_ist_day], NOW).status is CapStatus.DAILY_LIMIT


def test_an_attempt_at_23_59_ist_yesterday_does_not_count_for_today():
    last_minute_of_yesterday = datetime(2026, 12, 29, 18, 29, tzinfo=UTC)  # 23:59 IST on the 29th

    assert cap_check([last_minute_of_yesterday], NOW) == CapCheck(CapStatus.ALLOWED)


def test_the_ist_day_is_used_even_when_the_borrower_lives_in_another_timezone():
    # 20:00 UTC on the 30th is 01:30 IST on the 31st: a new IST day, though still the 30th in UTC.
    now = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)
    earlier_utc_day_same_ist_day = datetime(2026, 12, 30, 19, 0, tzinfo=UTC)

    assert cap_check([earlier_utc_day_same_ist_day], now).status is CapStatus.DAILY_LIMIT


# --- weekly ---


def test_three_attempts_in_the_last_seven_days_are_the_weekly_limit():
    times = [ago(days=1), ago(days=3), ago(days=5)]

    check = cap_check(times, NOW)

    assert check.status is CapStatus.WEEKLY_LIMIT


def test_the_weekly_limit_lifts_exactly_seven_days_after_the_third_newest_attempt():
    third_newest = ago(days=5)
    times = [ago(days=1), ago(days=3), third_newest]

    check = cap_check(times, NOW)

    assert check.next_eligible_at == third_newest + timedelta(days=7)


def test_the_weekly_release_is_the_third_newest_even_when_older_attempts_are_in_the_window_too():
    times = [ago(days=1), ago(days=2), ago(days=3), ago(days=6)]

    assert cap_check(times, NOW).next_eligible_at == ago(days=3) + timedelta(days=7)


def test_one_tick_before_the_release_the_borrower_is_still_blocked_and_at_the_release_allowed():
    third_newest = ago(days=5)
    times = [ago(days=1), ago(days=3), third_newest]
    release = third_newest + timedelta(days=7)

    assert cap_check(times, release - timedelta(seconds=1)).status is CapStatus.WEEKLY_LIMIT
    assert cap_check(times, release) == CapCheck(CapStatus.ALLOWED)


def test_an_attempt_exactly_seven_days_old_is_outside_the_window():
    times = [ago(days=1), ago(days=3), ago(days=7)]

    assert cap_check(times, NOW).status is CapStatus.ALLOWED


def test_an_attempt_just_inside_the_seven_day_window_still_counts():
    times = [ago(days=1), ago(days=3), ago(days=7) + timedelta(seconds=1)]

    assert cap_check(times, NOW).status is CapStatus.WEEKLY_LIMIT


def test_the_order_the_attempts_are_given_in_does_not_matter():
    times = [ago(days=5), ago(days=1), ago(days=3)]

    assert cap_check(times, NOW) == cap_check(sorted(times), NOW)
    assert cap_check(times, NOW).next_eligible_at == ago(days=5) + timedelta(days=7)


def test_times_read_from_the_database_without_a_timezone_are_taken_as_utc():
    naive = [moment.replace(tzinfo=None) for moment in (ago(days=1), ago(days=3), ago(days=5))]

    assert cap_check(naive, NOW).next_eligible_at == ago(days=5) + timedelta(days=7)


# --- both at once ---


def test_when_both_limits_apply_the_weekly_one_that_releases_later_is_reported():
    times = [ago(hours=1), ago(days=1), ago(days=2)]  # one today, three in the week

    check = cap_check(times, NOW)

    assert check == CapCheck(CapStatus.WEEKLY_LIMIT, ago(days=2) + timedelta(days=7))


def test_when_both_limits_apply_the_daily_one_that_releases_later_is_reported():
    # The weekly limit lifts 4 hours from now, tonight's IST midnight is 8.5 hours away.
    third_newest = NOW - timedelta(days=7) + timedelta(hours=4)
    times = [ago(hours=1), ago(days=3), third_newest]

    check = cap_check(times, NOW)

    assert check == CapCheck(CapStatus.DAILY_LIMIT, IST_MIDNIGHT)


def test_when_both_limits_lift_at_the_same_moment_the_daily_one_is_reported():
    now = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
    third_newest = IST_MIDNIGHT - timedelta(days=7)
    times = [datetime(2026, 12, 30, 9, 0, tzinfo=UTC), datetime(2026, 12, 27, 9, 0, tzinfo=UTC)]

    check = cap_check([*times, third_newest], now)

    assert third_newest + timedelta(days=7) == IST_MIDNIGHT
    assert check == CapCheck(CapStatus.DAILY_LIMIT, IST_MIDNIGHT)


# --- eligibility and the cap ---


def test_a_daily_limited_borrower_is_skipped_with_the_next_calling_window_after_the_release():
    decision = eligibility(borrower(), None, NOW, [ago(hours=2)])

    # The limit lifts at 00:00 IST, which is outside the hours, so the next dial is 08:00 IST.
    assert decision == Skip(SkipReason.DAILY_LIMIT, datetime(2026, 12, 31, 2, 30, tzinfo=UTC))


def test_a_weekly_limited_borrower_is_skipped_with_the_window_on_or_after_the_release():
    times = [ago(days=1), ago(days=3), ago(days=5)]

    decision = eligibility(borrower(), None, NOW, times)

    # Release 2027-01-01 10:00 UTC is 15:30 IST: already inside the hours.
    assert decision == Skip(SkipReason.WEEKLY_LIMIT, datetime(2027, 1, 1, 10, 0, tzinfo=UTC))


def test_the_next_eligible_time_is_judged_in_the_borrowers_own_timezone():
    decision = eligibility(borrower("Asia/Dubai"), None, NOW, [ago(hours=2)])

    # 00:00 IST is 22:30 in Dubai, so the next Dubai morning at 08:00 (04:00 UTC).
    assert decision == Skip(SkipReason.DAILY_LIMIT, datetime(2026, 12, 31, 4, 0, tzinfo=UTC))


def test_a_borrower_with_nothing_used_up_inside_the_hours_is_dialled():
    assert eligibility(borrower(), None, NOW, []) == Dial()


def test_the_cap_is_reported_before_the_calling_hours():
    after_hours = datetime(2026, 12, 30, 14, 0, tzinfo=UTC)  # 19:30 IST

    decision = eligibility(borrower(), None, after_hours, [ago(hours=5)])

    assert isinstance(decision, Skip)
    assert decision.reason is SkipReason.DAILY_LIMIT


def test_a_final_state_is_reported_before_the_cap():
    decision = eligibility(borrower(final_state=FinalState.WRONG_NUMBER), None, NOW, [ago(hours=2)])

    assert decision == Skip(SkipReason.FINAL_OUTCOME)


def test_the_two_cap_skips_read_as_the_messages_the_row_shows():
    assert SKIP_LABELS[SkipReason.DAILY_LIMIT] == "Skipped: daily limit reached"
    assert SKIP_LABELS[SkipReason.WEEKLY_LIMIT] == "Skipped: weekly limit reached"


# --- the attempts come from every campaign and every outcome ---


class Ledger:
    """Real campaigns and attempts in a real database, as the run engine would write them."""

    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock(NOW)
        self.audit = AuditTrail(engine, self.clock)

    def campaign_borrower(self, row: str = AARAV_ROW, name: str = "Wave") -> CampaignBorrower:
        self.clock.now = NOW
        campaign = campaigns.create_campaign(
            self.engine, self.clock, name, "b.csv", borrower_file(row)
        )
        with Session(self.engine) as db:
            statement = select(CampaignBorrower).where(CampaignBorrower.campaign_id == campaign.id)
            return db.exec(statement).one()

    def attempt_at(self, moment: datetime, borrower: CampaignBorrower) -> int:
        self.clock.now = moment
        return attempts.start_attempt(self.engine, self.audit, self.clock, borrower)

    def settle(self, attempt_id: int, outcome: AttemptOutcome) -> None:
        attempts.settle_attempt(self.engine, self.audit, self.clock, attempt_id, outcome)


def utc_times(moments) -> list[datetime]:
    return sorted(moment.replace(tzinfo=UTC) for moment in moments)


def test_attempts_of_one_customer_from_two_campaigns_are_all_counted(seeded_engine):
    ledger = Ledger(seeded_engine)
    first, second = ledger.campaign_borrower(name="First"), ledger.campaign_borrower(name="Second")
    ledger.attempt_at(ago(days=2), first)
    ledger.attempt_at(ago(days=1), second)

    times = attempts.dial_times_for_customer(seeded_engine, "cust-aarav")

    assert utc_times(times) == [ago(days=2), ago(days=1)]


def test_pending_failed_and_no_answer_attempts_count_alongside_a_connected_one(seeded_engine):
    ledger = Ledger(seeded_engine)
    borrower_row = ledger.campaign_borrower()
    outcomes = [None, AttemptOutcome.FAILED, AttemptOutcome.NO_ANSWER, AttemptOutcome.CONNECTED]
    for days, outcome in zip((4, 3, 2, 1), outcomes, strict=True):
        attempt_id = ledger.attempt_at(ago(days=days), borrower_row)
        if outcome is not None:
            ledger.settle(attempt_id, outcome)

    times = attempts.dial_times_for_customer(seeded_engine, "cust-aarav")

    assert len(times) == 4


def test_another_customers_attempts_are_not_counted(seeded_engine):
    ledger = Ledger(seeded_engine)
    ledger.attempt_at(
        ago(hours=2), ledger.campaign_borrower("cust-diya,loan-cust-diya,12500,2026-12-01,")
    )

    assert attempts.dial_times_for_customer(seeded_engine, "cust-aarav") == []


def test_attempts_from_two_campaigns_reach_the_weekly_limit_together(seeded_engine):
    ledger = Ledger(seeded_engine)
    first, second = ledger.campaign_borrower(name="First"), ledger.campaign_borrower(name="Second")
    ledger.attempt_at(ago(days=5), first)
    ledger.attempt_at(ago(days=3), second)
    ledger.attempt_at(ago(days=1), first)

    times = attempts.dial_times_for_customer(seeded_engine, "cust-aarav")

    assert cap_check(times, NOW).status is CapStatus.WEEKLY_LIMIT


def test_an_attempt_from_another_campaign_earlier_today_is_the_daily_limit(seeded_engine):
    ledger = Ledger(seeded_engine)
    other_campaign = ledger.campaign_borrower(name="Other")
    ledger.attempt_at(NOW - timedelta(hours=3), other_campaign)
    this_campaign = ledger.campaign_borrower(name="This")

    times = attempts.dial_times_for_customer(seeded_engine, "cust-aarav")

    assert eligibility(this_campaign, None, NOW, times) == Skip(
        SkipReason.DAILY_LIMIT, datetime(2026, 12, 31, 2, 30, tzinfo=UTC)
    )
