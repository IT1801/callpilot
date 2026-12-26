"""Campaign detail counts borrowers attempted, calls made and each outcome once, and shows no secrets."""

import json
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts as attempt_rules
from callpilot.collections.models import CampaignBorrower
from callpilot.conversation.models import Call
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import code_in
from tests.collections_support import (
    AARAV_ROW,
    DETAILS_SAID,
    TODAY_AT_TEN_UTC,
    borrowers,
    create_campaign,
    outbox_bodies,
    reminder_call,
)
from tests.support import FakeClock

DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
KARAN_ROW = "cust-karan,loan-cust-karan,45000,2026-10-15,Asia/Dubai"
ZERO_COUNTS = {"connected": 0, "noAnswer": 0, "failed": 0, "optedOut": 0, "promiseToPay": 0}


@pytest.fixture
def demo(demo_app):
    demo_app.clock.now = TODAY_AT_TEN_UTC
    return demo_app


class Ledger:
    """Attempts written the way the run engine writes them, in the order they are called."""

    def __init__(self, demo):
        self.demo = demo
        self.minutes = 0

    def attempt(
        self,
        borrower: CampaignBorrower,
        outcome: AttemptOutcome | None,
        call_id: str | None = None,
        detail: OutcomeDetail | None = None,
    ) -> None:
        self.minutes += 1
        clock = FakeClock(TODAY_AT_TEN_UTC - timedelta(days=3) + timedelta(minutes=self.minutes))
        audit = AuditTrail(self.demo.engine, clock)
        attempt_id = attempt_rules.start_attempt(self.demo.engine, audit, clock, borrower)
        if call_id is not None:
            self._store_call(borrower, call_id, clock.now)
            attempt_rules.link_call(self.demo.engine, attempt_id, call_id)
        if outcome is not None:
            attempt_rules.settle_attempt(
                self.demo.engine, audit, clock, attempt_id, outcome, detail
            )

    def _store_call(self, borrower: CampaignBorrower, call_id: str, started_at) -> None:
        with Session(self.demo.engine) as db:
            db.add(Call(id=call_id, customer_id=borrower.customer_id, started_at=started_at))
            db.commit()


def detail_of(demo, campaign_id: str) -> dict:
    demo.sign_in()
    return demo.client.get(f"/api/campaigns/{campaign_id}").json()


def test_a_campaign_nobody_has_called_shows_nothing_attempted_and_all_counts_at_zero(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW, KARAN_ROW)

    detail = detail_of(demo, campaign_id)

    assert (detail["attempted"], detail["total"], detail["callsMade"]) == (0, 3, 0)
    assert detail["outcomeCounts"] == ZERO_COUNTS
    assert [row["lastCallId"] for row in detail["borrowers"]] == [None, None, None]


def test_attempted_counts_borrowers_and_calls_made_counts_every_attempt(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW, KARAN_ROW)
    aarav, diya, _karan = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    ledger.attempt(aarav, AttemptOutcome.FAILED)
    ledger.attempt(aarav, AttemptOutcome.NO_ANSWER)
    ledger.attempt(diya, AttemptOutcome.CONNECTED)

    detail = detail_of(demo, campaign_id)

    assert (detail["attempted"], detail["total"], detail["callsMade"]) == (2, 3, 3)


def test_each_attempt_is_counted_once_under_its_own_outcome(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    [aarav] = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    for outcome in (
        AttemptOutcome.CONNECTED,
        AttemptOutcome.NO_ANSWER,
        AttemptOutcome.FAILED,
        AttemptOutcome.OPTED_OUT,
        AttemptOutcome.PROMISE_TO_PAY,
    ):
        ledger.attempt(aarav, outcome)

    detail = detail_of(demo, campaign_id)

    assert detail["outcomeCounts"] == {
        "connected": 1,
        "noAnswer": 1,
        "failed": 1,
        "optedOut": 1,
        "promiseToPay": 1,
    }
    assert detail["callsMade"] == 5


def test_two_attempts_with_the_same_outcome_count_twice(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    [aarav] = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    ledger.attempt(aarav, AttemptOutcome.NO_ANSWER)
    ledger.attempt(aarav, AttemptOutcome.NO_ANSWER)

    assert detail_of(demo, campaign_id)["outcomeCounts"]["noAnswer"] == 2


def test_a_pending_attempt_is_not_counted_under_any_outcome_but_the_borrower_is_attempted(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    [aarav] = borrowers(demo, campaign_id)
    Ledger(demo).attempt(aarav, None)

    detail = detail_of(demo, campaign_id)

    assert detail["outcomeCounts"] == ZERO_COUNTS
    assert detail["attempted"] == 1
    assert detail["borrowers"][0]["lastOutcome"] is None


def test_attempts_of_another_campaign_are_not_counted_here(demo):
    this_campaign = create_campaign(demo, AARAV_ROW, name="This")
    other_campaign = create_campaign(demo, AARAV_ROW, name="Other")
    Ledger(demo).attempt(borrowers(demo, other_campaign)[0], AttemptOutcome.CONNECTED)

    detail = detail_of(demo, this_campaign)

    assert (detail["attempted"], detail["callsMade"]) == (0, 0)
    assert detail["outcomeCounts"] == ZERO_COUNTS
    assert detail["borrowers"][0]["attemptsLast7Days"] == 1


def test_an_attempted_row_shows_its_latest_calls_id_outcome_and_detail(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav, _diya = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    ledger.attempt(aarav, AttemptOutcome.CONNECTED, "call-first", OutcomeDetail.NOT_AVAILABLE)
    ledger.attempt(aarav, AttemptOutcome.CONNECTED, "call-second", OutcomeDetail.NO_PROMISE)

    first, second = detail_of(demo, campaign_id)["borrowers"]

    assert (first["lastCallId"], first["lastOutcome"], first["lastDetail"]) == (
        "call-second",
        "connected",
        "no_promise",
    )
    assert (second["lastCallId"], second["lastOutcome"]) == (None, None)


def test_an_attempt_that_never_reached_a_call_has_no_call_id(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    Ledger(demo).attempt(borrowers(demo, campaign_id)[0], AttemptOutcome.NO_ANSWER)

    [row] = detail_of(demo, campaign_id)["borrowers"]

    assert (row["lastOutcome"], row["lastCallId"]) == ("no_answer", None)


def test_the_stored_call_id_is_the_one_that_opens_that_calls_transcript(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    Ledger(demo).attempt(borrowers(demo, campaign_id)[0], AttemptOutcome.CONNECTED, "call-xyz")
    [row] = detail_of(demo, campaign_id)["borrowers"]

    assert demo.client.get(f"/api/calls/{row['lastCallId']}").status_code == 200


# --- nothing secret on the campaign screens ---

SECRET_VALUES = {
    "date of birth": "1988-04-12",
    "full account number": "501200004821",
    "the date of birth as spoken": "April 12",
}


def test_after_a_verified_call_nothing_the_borrower_gave_appears_in_any_campaign_response(
    make_shared_loop_app,
):
    demo = make_shared_loop_app(llm_brain=demo_reply)
    with reminder_call(demo) as reminder:
        reminder.give_the_verification_items()
        passcode = code_in(outbox_bodies(demo)[0])
        reminder.type_the_code_from_the_text()
        reminder.say("5000 by 2027-01-10")
        scanned = {
            "detail": json.dumps(detail_of(demo, reminder.campaign_id)),
            "list": json.dumps(demo.client.get("/api/campaigns").json()),
        }
    secrets = {**SECRET_VALUES, "the passcode": passcode, "the spoken details": DETAILS_SAID}

    for place, text in scanned.items():
        for name, value in secrets.items():
            assert value not in text, f"{name} found in the campaign {place}"
        assert "passcode" not in text.lower(), f"the word passcode found in the campaign {place}"


def test_the_detail_json_has_only_the_documented_keys(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)

    detail = detail_of(demo, campaign_id)

    assert set(detail) == {
        "campaign",
        "attempted",
        "total",
        "callsMade",
        "outcomeCounts",
        "borrowers",
    }
    assert set(detail["borrowers"][0]) == {
        "row",
        "name",
        "loanId",
        "overdueAmountPaise",
        "attemptsLast7Days",
        "lastOutcome",
        "lastDetail",
        "lastCallId",
        "isBeingCalled",
        "promise",
        "nextEligibleIst",
        "skipReason",
    }


def test_no_borrower_row_holds_any_customer_identity_beyond_the_name_and_loan(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    with Session(demo.engine) as db:
        stored = db.exec(select(CampaignBorrower)).one()

    text = json.dumps(detail_of(demo, campaign_id))

    for value in ("501200004821", "1988-04-12", "98765"):
        assert value not in text
    assert stored.loan_id in text


# --- isBeingCalled ---


def being_called(demo, campaign_id: str) -> list[bool]:
    return [row["isBeingCalled"] for row in detail_of(demo, campaign_id)["borrowers"]]


def test_a_borrower_who_was_never_called_is_not_being_called(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)

    assert being_called(demo, campaign_id) == [False]


def test_a_borrower_whose_latest_attempt_is_pending_is_being_called(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    Ledger(demo).attempt(borrowers(demo, campaign_id)[0], None)

    assert being_called(demo, campaign_id) == [True, False]


def test_a_borrower_is_no_longer_being_called_once_the_attempt_has_an_outcome(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    Ledger(demo).attempt(borrowers(demo, campaign_id)[0], AttemptOutcome.NO_ANSWER)

    assert being_called(demo, campaign_id) == [False]


def test_a_pending_attempt_in_another_campaign_does_not_make_this_row_being_called(demo):
    this_campaign = create_campaign(demo, AARAV_ROW, name="This")
    other_campaign = create_campaign(demo, AARAV_ROW, name="Other")
    Ledger(demo).attempt(borrowers(demo, other_campaign)[0], None)

    assert being_called(demo, this_campaign) == [False]
    assert being_called(demo, other_campaign) == [True]


def test_a_new_pending_attempt_after_an_earlier_finished_one_is_being_called_again(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    [aarav] = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    ledger.attempt(aarav, AttemptOutcome.NO_ANSWER)
    assert being_called(demo, campaign_id) == [False]

    ledger.attempt(aarav, None)

    assert being_called(demo, campaign_id) == [True]


def test_a_finished_latest_attempt_wins_over_an_earlier_pending_one(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    [aarav] = borrowers(demo, campaign_id)
    ledger = Ledger(demo)
    ledger.attempt(aarav, None)
    ledger.attempt(aarav, AttemptOutcome.FAILED)

    assert being_called(demo, campaign_id) == [False]
