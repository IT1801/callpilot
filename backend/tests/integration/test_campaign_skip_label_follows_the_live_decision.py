"""A skipped row's label and next eligible time always come from the same live decision."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts as attempt_rules
from callpilot.collections.models import (
    CampaignBorrower,
    ContactHold,
    FinalState,
    HoldReason,
)
from callpilot.conversation.models import Call
from callpilot.conversation.outbound import AttemptOutcome
from tests.collections_support import (
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    borrowers,
    create_campaign,
    start_run,
    wait_for_run_to_end,
)
from tests.support import FakeClock

NOW = TODAY_AT_TEN_UTC  # 15:30 IST on 30 December 2026


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app()
    app.clock.now = NOW
    return app


def ago(**delta: float) -> datetime:
    return NOW - timedelta(**delta)


def earlier_attempt(demo, moment: datetime) -> None:
    other = create_campaign(demo, AARAV_ROW, name=f"Earlier wave {moment.isoformat()}")
    clock = FakeClock(moment)
    attempt_id = attempt_rules.start_attempt(
        demo.engine, AuditTrail(demo.engine, clock), clock, borrowers(demo, other)[0]
    )
    attempt_rules.settle_attempt(
        demo.engine, AuditTrail(demo.engine, clock), clock, attempt_id, AttemptOutcome.NO_ANSWER
    )


def run_to_the_end(demo, campaign_id: str) -> None:
    demo.sign_in()
    assert start_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)


def row_of(demo, campaign_id: str) -> tuple[str | None, str | None]:
    demo.sign_in()
    [row] = demo.client.get(f"/api/campaigns/{campaign_id}").json()["borrowers"]
    return row["skipReason"], row["nextEligibleIst"]


# --- label and time agree for each kind of skip ---


def test_a_daily_limit_skip_shows_the_daily_label_and_the_next_morning(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    run_to_the_end(demo, campaign_id)

    assert row_of(demo, campaign_id) == (
        "Skipped: daily limit reached",
        "2026-12-31T08:00:00+05:30",
    )


def test_a_weekly_limit_skip_shows_the_weekly_label_and_the_release_time(demo):
    for days in (1, 3, 5):
        earlier_attempt(demo, ago(days=days))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    run_to_the_end(demo, campaign_id)

    assert row_of(demo, campaign_id) == (
        "Skipped: weekly limit reached",
        "2027-01-01T15:30:00+05:30",
    )


def test_an_outside_hours_skip_shows_that_label_and_the_next_opening(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    demo.clock.now = datetime(2026, 12, 30, 14, 0, tzinfo=UTC)  # 19:30 IST

    run_to_the_end(demo, campaign_id)

    assert row_of(demo, campaign_id) == (
        "Skipped: outside calling hours",
        "2026-12-31T08:00:00+05:30",
    )


def test_a_final_outcome_skip_has_a_label_and_no_time(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    with Session(demo.engine) as db:
        borrower = db.get(CampaignBorrower, borrowers(demo, campaign_id)[0].id)
        borrower.final_state = FinalState.OPTED_OUT
        db.add(borrower)
        db.commit()

    run_to_the_end(demo, campaign_id)

    assert row_of(demo, campaign_id) == ("Skipped: already has a final outcome", None)


# --- when the live decision is to dial, both go away ---


def test_when_the_daily_limit_has_lifted_both_the_label_and_the_time_are_gone(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")
    run_to_the_end(demo, campaign_id)
    assert row_of(demo, campaign_id)[0] is not None

    demo.clock.now = datetime(2026, 12, 31, 5, 0, tzinfo=UTC)  # 10:30 IST the next morning

    assert row_of(demo, campaign_id) == (None, None)


def test_when_the_weekly_limit_has_lifted_both_the_label_and_the_time_are_gone(demo):
    for days in (1, 3, 5):
        earlier_attempt(demo, ago(days=days))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")
    run_to_the_end(demo, campaign_id)

    demo.clock.now = ago(days=5) + timedelta(days=7)

    assert row_of(demo, campaign_id) == (None, None)


def test_when_the_hours_have_opened_again_both_the_label_and_the_time_are_gone(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    demo.clock.now = datetime(2026, 12, 30, 14, 0, tzinfo=UTC)  # 19:30 IST
    run_to_the_end(demo, campaign_id)

    demo.clock.now = datetime(2026, 12, 31, 4, 0, tzinfo=UTC)  # 09:30 IST the next day

    assert row_of(demo, campaign_id) == (None, None)


# --- when things change after the skip, the label follows ---


def test_when_another_campaign_adds_attempts_after_the_skip_the_label_moves_with_the_time(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")
    run_to_the_end(demo, campaign_id)
    assert row_of(demo, campaign_id)[0] == "Skipped: daily limit reached"

    earlier_attempt(demo, ago(days=1))
    earlier_attempt(demo, ago(days=2))

    assert row_of(demo, campaign_id) == (
        "Skipped: weekly limit reached",
        "2027-01-04T15:30:00+05:30",
    )


def test_when_a_hold_is_placed_after_the_skip_the_label_shows_the_hold_and_no_time(demo):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")
    run_to_the_end(demo, campaign_id)
    with Session(demo.engine) as db:
        db.add(Call(id="call-1", customer_id="cust-aarav", started_at=NOW))
        db.commit()
        db.add(
            ContactHold(
                customer_id="cust-aarav",
                reason=HoldReason.DISPUTE,
                call_id="call-1",
                campaign_id=campaign_id,
                created_at=NOW,
            )
        )
        db.commit()

    assert row_of(demo, campaign_id) == ("Skipped: on hold (dispute)", None)


# --- only a borrower a run has skipped shows a skip ---


def test_a_borrower_no_run_has_visited_shows_no_label_and_no_time_even_when_the_cap_would_block(
    demo,
):
    earlier_attempt(demo, ago(hours=3))
    campaign_id = create_campaign(demo, AARAV_ROW, name="This wave")

    assert row_of(demo, campaign_id) == (None, None)
