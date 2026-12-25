"""A run keeps to one attempt a day and three a week per borrower, counted across every campaign."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from callpilot.app import create_app
from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts as attempt_rules
from callpilot.collections.contact_rules import SKIP_LABELS, SkipReason
from callpilot.collections.models import (
    Campaign,
    CampaignBorrower,
    CampaignStatus,
    FinalState,
)
from callpilot.conversation.outbound import AttemptOutcome
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    attempts,
    borrowers,
    campaign_status,
    create_campaign,
    start_run,
    wait_for_run_to_end,
)
from tests.conftest import SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD
from tests.support import FakeClock, wait_until

NOW = TODAY_AT_TEN_UTC
NEW_YORK_ROW = "cust-aarav,loan-cust-aarav,36900.00,2026-11-05,America/New_York"
DAILY_LABEL = "Skipped: daily limit reached"
WEEKLY_LABEL = "Skipped: weekly limit reached"


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app()
    app.clock.now = NOW
    return app


def ago(**delta: float) -> datetime:
    return NOW - timedelta(**delta)


def earlier_attempt(
    demo, moment: datetime, outcome: AttemptOutcome | None = AttemptOutcome.NO_ANSWER
) -> str:
    """An attempt Aarav already had, in a campaign of its own; returns that campaign's id."""
    other_campaign = create_campaign(demo, AARAV_ROW, name=f"Earlier wave {moment.isoformat()}")
    borrower = borrowers(demo, other_campaign)[0]
    audit, clock = AuditTrail(demo.engine, FakeClock(moment)), FakeClock(moment)
    attempt_id = attempt_rules.start_attempt(demo.engine, audit, clock, borrower)
    if outcome is not None:
        attempt_rules.settle_attempt(demo.engine, audit, clock, attempt_id, outcome)
    return other_campaign


def run_to_the_end(demo, campaign_id: str) -> None:
    demo.sign_in()  # the session may have expired while the test moved the clock
    assert start_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)


def the_row(demo, campaign_id: str) -> dict:
    [row] = demo.client.get(f"/api/campaigns/{campaign_id}").json()["borrowers"]
    return row


# --- daily ---


def test_a_borrower_who_had_an_attempt_earlier_today_in_another_campaign_is_skipped_not_rung(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")
    phone = FakeSoftphone(demo, AARAV).open()

    run_to_the_end(demo, campaign_id)

    assert phone.rings == []
    [earlier] = attempts(demo)
    assert earlier.campaign_id != campaign_id
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.DAILY_LIMIT
    phone.close()


def test_the_skipped_row_says_daily_limit_reached_and_shows_the_next_eligible_time(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, campaign_id)

    row = the_row(demo, campaign_id)
    assert row["skipReason"] == DAILY_LABEL == SKIP_LABELS[SkipReason.DAILY_LIMIT]
    assert row["nextEligibleIst"] == "2026-12-31T08:00:00+05:30"


def test_a_skipped_borrower_uses_no_attempt_and_no_call_is_counted(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, campaign_id)

    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()
    assert len(attempts(demo)) == 1
    assert (detail["attempted"], detail["callsMade"]) == (0, 0)
    assert detail["borrowers"][0]["attemptsLast7Days"] == 1


@pytest.mark.parametrize(
    ("now", "is_dialled"),
    [
        (datetime(2026, 12, 29, 18, 29, 59, tzinfo=UTC), False),  # 23:59:59 IST on the 29th
        (datetime(2026, 12, 29, 18, 30, 0, tzinfo=UTC), True),  # 00:00 IST on the 30th
    ],
)
def test_the_daily_limit_lifts_at_midnight_in_india_not_in_the_borrowers_own_timezone(
    demo, now, is_dialled
):
    # 13:29 and 13:30 in New York: open for calling both times, so only the cap decides.
    earlier_attempt(demo, datetime(2026, 12, 29, 8, 0, tzinfo=UTC))  # 13:30 IST on the 29th
    campaign_id = create_campaign(demo, NEW_YORK_ROW, name="Second wave")
    demo.clock.now = now

    run_to_the_end(demo, campaign_id)

    assert len(attempts(demo)) == (2 if is_dialled else 1)
    expected_skip = None if is_dialled else SkipReason.DAILY_LIMIT
    assert borrowers(demo, campaign_id)[0].last_skip_reason == expected_skip


# --- weekly ---


def test_three_attempts_in_the_last_seven_days_from_other_campaigns_skip_with_the_weekly_label(
    demo,
):
    for days in (1, 3, 5):
        earlier_attempt(demo, ago(days=days))
    campaign_id = create_campaign(demo, AARAV_ROW, name="Fourth wave")

    run_to_the_end(demo, campaign_id)

    row = the_row(demo, campaign_id)
    assert row["skipReason"] == WEEKLY_LABEL == SKIP_LABELS[SkipReason.WEEKLY_LIMIT]
    assert row["nextEligibleIst"] == "2027-01-01T15:30:00+05:30"
    assert len(attempts(demo)) == 3


def test_the_weekly_limit_lifts_exactly_seven_days_after_the_third_newest_attempt(demo):
    for days in (1, 3, 5):
        earlier_attempt(demo, ago(days=days))
    release = ago(days=5) + timedelta(days=7)
    campaign_id = create_campaign(demo, AARAV_ROW, name="Fourth wave")

    demo.clock.now = release - timedelta(seconds=1)
    run_to_the_end(demo, campaign_id)
    assert len(attempts(demo)) == 3

    demo.clock.now = release
    run_to_the_end(demo, campaign_id)
    assert len(attempts(demo)) == 4


def test_when_both_limits_apply_the_row_shows_the_one_that_lifts_later(demo):
    for moment in (ago(hours=3), ago(days=1), ago(days=2)):
        earlier_attempt(demo, moment)
    campaign_id = create_campaign(demo, AARAV_ROW, name="Fourth wave")

    run_to_the_end(demo, campaign_id)

    row = the_row(demo, campaign_id)
    assert row["skipReason"] == WEEKLY_LABEL
    assert row["nextEligibleIst"] == "2027-01-04T15:30:00+05:30"


# --- every outcome counts ---


@pytest.mark.parametrize(
    "outcome",
    [
        None,
        AttemptOutcome.FAILED,
        AttemptOutcome.NO_ANSWER,
        AttemptOutcome.CONNECTED,
        AttemptOutcome.OPTED_OUT,
        AttemptOutcome.PROMISE_TO_PAY,
    ],
    ids=lambda outcome: "pending" if outcome is None else outcome.value,
)
def test_an_attempt_counts_toward_the_daily_limit_whatever_its_outcome(demo, outcome):
    earlier_attempt(demo, ago(hours=2), outcome)
    campaign_id = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, campaign_id)

    assert len(attempts(demo)) == 1
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.DAILY_LIMIT


def test_a_ring_nobody_answers_still_uses_the_days_attempt_for_the_next_campaign(demo):
    first = create_campaign(demo, AARAV_ROW, name="First wave")
    run_to_the_end(demo, first)
    assert [attempt.outcome for attempt in attempts(demo)] == [AttemptOutcome.NO_ANSWER]
    second = create_campaign(demo, AARAV_ROW, name="Second wave")

    run_to_the_end(demo, second)

    assert len(attempts(demo)) == 1
    assert borrowers(demo, second)[0].last_skip_reason == SkipReason.DAILY_LIMIT


# --- restart ---


def test_after_a_restart_mid_call_the_recovered_attempt_still_uses_up_the_day(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    pending_id = attempt_rules.start_attempt(
        demo.engine,
        AuditTrail(demo.engine, demo.clock),
        demo.clock,
        borrowers(demo, campaign_id)[0],
    )
    with Session(demo.engine) as db:
        campaign = db.get(Campaign, campaign_id)
        campaign.status = CampaignStatus.RUNNING
        db.add(campaign)
        db.commit()

    with TestClient(create_app(demo.settings, demo.clock)) as restarted:
        sign_in = restarted.post(
            "/api/auth/sign-in",
            json={"email": SUPERVISOR_EMAIL, "password": SUPERVISOR_PASSWORD},
        )
        assert sign_in.status_code == 200
        assert restarted.post(f"/api/campaigns/{campaign_id}/run").status_code == 202
        wait_until(lambda: campaign_status(demo, campaign_id) != "running", "the run to end")

    [only_attempt] = attempts(demo)
    assert (only_attempt.id, only_attempt.outcome) == (pending_id, AttemptOutcome.FAILED)
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.DAILY_LIMIT


# --- final states ---


@pytest.mark.parametrize("final_state", list(FinalState))
def test_a_borrower_with_a_final_state_is_not_dialled_again_in_that_campaign(demo, final_state):
    campaign_id = create_campaign(demo, AARAV_ROW, name="Finished business")
    with Session(demo.engine) as db:
        borrower = db.exec(select(CampaignBorrower)).one()
        borrower.final_state = final_state
        db.add(borrower)
        db.commit()
    phone = FakeSoftphone(demo, AARAV).open()

    run_to_the_end(demo, campaign_id)

    assert phone.rings == []
    assert attempts(demo) == []
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.FINAL_OUTCOME
    phone.close()


@pytest.mark.parametrize("final_state", list(FinalState))
def test_a_final_state_in_one_campaign_does_not_stop_a_dial_in_another_within_the_cap(
    demo, final_state
):
    first = earlier_attempt(demo, ago(days=2), AttemptOutcome.PROMISE_TO_PAY)
    with Session(demo.engine) as db:
        borrower = db.exec(select(CampaignBorrower)).one()
        borrower.final_state = final_state
        db.add(borrower)
        db.commit()
    second = create_campaign(demo, AARAV_ROW, name="Next wave")

    run_to_the_end(demo, second)

    assert [attempt.campaign_id for attempt in attempts(demo)] == [first, second]
    assert borrowers(demo, second)[0].last_skip_reason is None


def test_the_attempt_that_ended_in_a_final_state_still_counts_toward_the_cap_of_another_campaign(
    demo,
):
    earlier_attempt(demo, ago(hours=2), AttemptOutcome.PROMISE_TO_PAY)
    with Session(demo.engine) as db:
        borrower = db.exec(select(CampaignBorrower)).one()
        borrower.final_state = FinalState.PROMISE_TO_PAY
        db.add(borrower)
        db.commit()
    second = create_campaign(demo, AARAV_ROW, name="Next wave")

    run_to_the_end(demo, second)

    assert len(attempts(demo)) == 1
    assert borrowers(demo, second)[0].last_skip_reason == SkipReason.DAILY_LIMIT


# --- the campaign detail ---


def test_attempts_in_the_last_7_days_counts_every_campaign_and_leaves_out_older_ones(demo):
    for moment in (ago(days=1), ago(days=3), ago(days=8)):
        earlier_attempt(demo, moment)
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    assert the_row(demo, campaign_id)["attemptsLast7Days"] == 2


def test_the_row_shows_no_skip_and_no_next_time_before_a_run_has_skipped_it(demo):
    for days in (1, 3, 5):
        earlier_attempt(demo, ago(days=days))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    row = the_row(demo, campaign_id)

    assert (row["skipReason"], row["nextEligibleIst"]) == (None, None)
    assert row["attemptsLast7Days"] == 3


def test_the_next_eligible_time_is_worked_out_live_from_the_attempts_the_borrower_has_now(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")
    run_to_the_end(demo, campaign_id)
    assert the_row(demo, campaign_id)["nextEligibleIst"] == "2026-12-31T08:00:00+05:30"

    earlier_attempt(demo, ago(days=1))
    earlier_attempt(demo, ago(days=2))

    row = the_row(demo, campaign_id)
    assert row["attemptsLast7Days"] == 3
    assert row["nextEligibleIst"] == "2027-01-04T15:30:00+05:30"
