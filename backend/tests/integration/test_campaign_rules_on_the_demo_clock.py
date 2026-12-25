"""With CALLPILOT_DEMO_CLOCK_OFFSET set, the cap, the hours and every IST time use the shifted clock."""

from datetime import UTC, datetime, timedelta

import pytest

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts as attempt_rules
from callpilot.collections.contact_rules import SkipReason
from callpilot.conversation.outbound import AttemptOutcome
from tests.collections_support import (
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    attempts,
    borrowers,
    create_campaign,
    start_run,
    wait_for_run_to_end,
)
from tests.support import FakeClock

NOW = TODAY_AT_TEN_UTC  # 15:30 IST on 30 December, unshifted


def seed_attempt(demo, moment: datetime) -> None:
    """An attempt of Aarav's from another campaign, made at a real (unshifted) moment."""
    other = create_campaign(demo, AARAV_ROW, name=f"Earlier wave {moment.isoformat()}")
    clock = FakeClock(moment)
    attempt_rules.start_attempt(
        demo.engine, AuditTrail(demo.engine, clock), clock, borrowers(demo, other)[0]
    )


def run_to_the_end(demo, campaign_id: str) -> None:
    demo.sign_in()
    assert start_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)


@pytest.fixture
def make_demo(make_shared_loop_app):
    def make(**settings):
        demo = make_shared_loop_app(**settings)
        demo.clock.now = NOW
        return demo

    return make


def test_an_attempt_made_today_by_the_real_clock_is_yesterday_once_the_clock_is_shifted_a_day(
    make_demo,
):
    demo = make_demo(demo_clock_offset_minutes=24 * 60)  # shifted: 15:30 IST on 31 December
    seed_attempt(demo, NOW - timedelta(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, campaign_id)

    assert [attempt.outcome for attempt in attempts(demo)][-1] is AttemptOutcome.NO_ANSWER
    assert len(attempts(demo)) == 2
    assert borrowers(demo, campaign_id)[0].last_skip_reason is None


def test_the_same_attempt_blocks_the_day_when_the_clock_is_not_shifted(make_demo):
    demo = make_demo()
    seed_attempt(demo, NOW - timedelta(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, campaign_id)

    assert len(attempts(demo)) == 1
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.DAILY_LIMIT


@pytest.mark.parametrize(
    ("settings", "is_dialled"),
    [({"demo_clock_offset_minutes": 120}, True), ({}, False)],
    ids=["shifted-two-hours-the-oldest-attempt-has-aged-out", "not-shifted-three-in-the-week"],
)
def test_the_weekly_limit_is_judged_on_the_shifted_clock(make_demo, settings, is_dialled):
    demo = make_demo(**settings)
    for age in (timedelta(days=1), timedelta(days=3), timedelta(days=6, hours=23)):
        seed_attempt(demo, NOW - age)
    campaign_id = create_campaign(demo, AARAV_ROW, name="Fourth wave")

    run_to_the_end(demo, campaign_id)

    assert len(attempts(demo)) == (4 if is_dialled else 3)
    expected_skip = None if is_dialled else SkipReason.WEEKLY_LIMIT
    assert borrowers(demo, campaign_id)[0].last_skip_reason == expected_skip


def test_the_attempts_in_the_last_7_days_use_the_shifted_clock_to_age_attempts_out(make_demo):
    demo = make_demo(demo_clock_offset_minutes=10 * 60)
    seed_attempt(demo, NOW - timedelta(days=6, hours=20))  # 6d 20h before real now
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()

    # Shifted ten hours on, that attempt is 7d 6h old: outside the week.
    assert detail["borrowers"][0]["attemptsLast7Days"] == 0


def test_the_same_attempt_is_still_inside_the_week_when_the_clock_is_not_shifted(make_demo):
    demo = make_demo()
    seed_attempt(demo, NOW - timedelta(days=6, hours=20))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()

    assert detail["borrowers"][0]["attemptsLast7Days"] == 1


def test_the_next_eligible_time_on_a_skipped_row_is_worked_out_on_the_shifted_clock(make_demo):
    demo = make_demo(demo_clock_offset_minutes=10 * 60)  # shifted: 01:30 IST on 31 December
    campaign_id = create_campaign(demo, AARAV_ROW)

    run_to_the_end(demo, campaign_id)

    [row] = demo.client.get(f"/api/campaigns/{campaign_id}").json()["borrowers"]
    assert row["skipReason"] == "Skipped: outside calling hours"
    assert row["nextEligibleIst"] == "2026-12-31T08:00:00+05:30"


def test_campaign_created_times_and_attempt_times_show_the_shifted_ist_time(make_demo):
    demo = make_demo(demo_clock_offset_minutes=-60)  # shifted: 14:30 IST
    campaign_id = create_campaign(demo, AARAV_ROW)

    run_to_the_end(demo, campaign_id)

    [campaign] = demo.client.get("/api/campaigns").json()
    [attempt] = attempts(demo)
    assert campaign["createdAtIst"] == "2026-12-30T14:30:00+05:30"
    assert attempt.dialled_at.replace(tzinfo=UTC) == datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
