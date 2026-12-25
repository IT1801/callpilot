"""A call's link to its campaign hands out loan facts to a T2 caller only, and records what happened."""

from datetime import date

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts, campaigns
from callpilot.collections.call_link import CampaignCallLink
from callpilot.collections.models import CallAttempt, CampaignBorrower, PromiseToPay
from callpilot.conversation.models import Call
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.promise import (
    AmountTooHigh,
    DateOutOfWindow,
    OverdueFacts,
    PromiseDraft,
    PromiseOk,
)
from tests.card_support import audit_events, t1_caller, t2_caller
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    LOAN_CAMPAIGN_NAME,
    TODAY_AT_TEN_UTC,
    borrower_file,
)
from tests.support import FakeClock

DRAFT = PromiseDraft(5000, date(2027, 1, 10), is_partial=True)


class Bench:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock(TODAY_AT_TEN_UTC)
        self.audit = AuditTrail(engine, self.clock)
        self.published: list[dict] = []
        campaign = campaigns.create_campaign(
            engine, self.clock, LOAN_CAMPAIGN_NAME, "b.csv", borrower_file(AARAV_ROW)
        )
        self.campaign_id = campaign.id
        with Session(engine) as db:
            self.borrower = db.exec(select(CampaignBorrower)).one()
        self.attempt_id = attempts.start_attempt(engine, self.audit, self.clock, self.borrower)
        self.link = CampaignCallLink(
            engine,
            self.audit,
            self.clock,
            self.published.append,
            self.attempt_id,
            self.borrower.id,
            self.campaign_id,
        )

    def open_call(self, call_id: str = "call-1") -> None:
        with Session(self.engine) as db:
            db.add(Call(id=call_id, customer_id=AARAV, started_at=self.clock()))
            db.commit()
        self.link.call_opened(call_id)

    def attempt(self) -> CallAttempt:
        with Session(self.engine) as db:
            return db.get(CallAttempt, self.attempt_id)

    def promise_rows(self) -> list[PromiseToPay]:
        with Session(self.engine) as db:
            return list(db.exec(select(PromiseToPay)))

    def final_state(self):
        with Session(self.engine) as db:
            return db.get(CampaignBorrower, self.borrower.id).final_state


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


# --- loan facts need a T2 caller ---


def test_a_t2_caller_gets_the_overdue_facts_from_the_campaign_record(bench):
    facts = bench.link.overdue_facts(t2_caller(bench.engine, AARAV))

    assert facts == OverdueFacts(3_690_000, date(2026, 11, 5))


def test_a_t1_caller_is_refused_the_overdue_facts(bench):
    with pytest.raises(PermissionError):
        bench.link.overdue_facts(t1_caller(bench.engine, AARAV))


def test_a_t2_caller_who_is_not_the_borrower_is_refused_the_overdue_facts(bench):
    with pytest.raises(PermissionError):
        bench.link.overdue_facts(t2_caller(bench.engine, "cust-diya"))


def test_a_t1_caller_cannot_check_a_promise(bench):
    with pytest.raises(PermissionError):
        bench.link.check_promise(t1_caller(bench.engine, AARAV), 5000, date(2027, 1, 10))


def test_a_t1_caller_cannot_record_a_promise_and_nothing_is_stored(bench):
    bench.open_call()

    with pytest.raises(PermissionError):
        bench.link.record_promise(t1_caller(bench.engine, AARAV), DRAFT)

    assert bench.promise_rows() == []
    assert bench.final_state() is None


def test_checking_a_promise_uses_the_clock_for_today_and_the_borrowers_overdue_amount(bench):
    caller = t2_caller(bench.engine, AARAV)

    assert bench.link.check_promise(caller, 5000, date(2027, 1, 13)) == PromiseOk(is_partial=True)
    assert bench.link.check_promise(caller, 5000, date(2027, 1, 14)) == DateOutOfWindow(
        date(2027, 1, 13)
    )
    assert bench.link.check_promise(caller, 36901, date(2027, 1, 10)) == AmountTooHigh(36900)


# --- recording a promise ---


def test_a_promise_is_stored_with_the_loan_amount_and_date_and_the_borrower_becomes_final(bench):
    bench.open_call()

    recorded = bench.link.record_promise(t2_caller(bench.engine, AARAV), DRAFT)

    [row] = bench.promise_rows()
    assert recorded is True
    assert (row.call_id, row.campaign_id, row.loan_id) == (
        "call-1",
        bench.campaign_id,
        "loan-cust-aarav",
    )
    assert (row.amount_rupees, row.promised_for, row.is_partial) == (5000, date(2027, 1, 10), True)
    assert bench.final_state().value == "promise_to_pay"


def test_a_second_promise_for_the_same_call_is_refused_and_only_one_row_exists(bench):
    bench.open_call()
    caller = t2_caller(bench.engine, AARAV)
    bench.link.record_promise(caller, DRAFT)

    second = bench.link.record_promise(caller, PromiseDraft(100, date(2027, 1, 11), True))

    assert second is False
    assert [row.amount_rupees for row in bench.promise_rows()] == [5000]


def test_a_promise_outside_the_limits_is_refused_again_at_the_point_of_recording(bench):
    bench.open_call()
    caller = t2_caller(bench.engine, AARAV)

    too_high = bench.link.record_promise(caller, PromiseDraft(99_999, date(2027, 1, 10), False))
    too_late = bench.link.record_promise(caller, PromiseDraft(100, date(2027, 3, 1), True))

    assert (too_high, too_late) == (False, False)
    assert bench.promise_rows() == []
    assert bench.final_state() is None


def test_the_promise_audit_event_carries_campaign_loan_amount_and_date(bench):
    bench.open_call()

    bench.link.record_promise(t2_caller(bench.engine, AARAV), DRAFT)

    [event] = audit_events(bench.engine, "promise.recorded")
    assert event.call_id == "call-1"
    assert event.details == {
        "campaign_id": bench.campaign_id,
        "loan_id": "loan-cust-aarav",
        "amount_rupees": "5000",
        "promised_for": "2027-01-10",
    }
    assert event.occurred_at_ist == "2026-12-30T15:30:00+05:30"


def test_a_refused_promise_writes_no_promise_audit_event(bench):
    bench.open_call()
    caller = t2_caller(bench.engine, AARAV)
    bench.link.record_promise(caller, DRAFT)
    bench.link.record_promise(caller, DRAFT)

    assert len(audit_events(bench.engine, "promise.recorded")) == 1


# --- the attempt's records ---


def test_starting_an_attempt_saves_a_pending_attempt_and_audits_it_without_loan_data(bench):
    attempt = bench.attempt()
    [event] = audit_events(bench.engine, "call_attempt.started")

    assert (attempt.outcome, attempt.settled_at) == (None, None)
    assert attempt.dialled_at.replace(tzinfo=None) == TODAY_AT_TEN_UTC.replace(tzinfo=None)
    assert event.details == {"campaign_id": bench.campaign_id, "customer_id": AARAV}


def test_opening_the_call_links_it_to_the_attempt_and_tells_the_campaign_page(bench):
    bench.open_call("call-9")

    assert bench.attempt().call_id == "call-9"
    assert bench.published == [{"type": "campaign.updated", "campaignId": bench.campaign_id}]


def test_ending_the_call_settles_the_attempt_with_the_precedence_rules_and_audits_it(bench):
    bench.open_call()
    bench.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)
    bench.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.HANDED_TO_PERSON)

    bench.link.call_ended()

    attempt = bench.attempt()
    [event] = audit_events(bench.engine, "call_attempt.outcome")
    assert (attempt.outcome, attempt.detail) == (AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)
    assert attempt.settled_at is not None
    assert event.call_id == "call-1"
    assert event.details == {
        "campaign_id": bench.campaign_id,
        "customer_id": AARAV,
        "outcome": "connected",
        "detail": "no_promise",
    }


def test_a_recorded_promise_settles_the_attempt_as_promise_to_pay_without_a_detail(bench):
    bench.open_call()
    bench.link.record_promise(t2_caller(bench.engine, AARAV), DRAFT)

    bench.link.call_ended()

    assert (bench.attempt().outcome, bench.attempt().detail) == (
        AttemptOutcome.PROMISE_TO_PAY,
        None,
    )
    [event] = audit_events(bench.engine, "call_attempt.outcome")
    assert event.details["outcome"] == "promise_to_pay"
    assert "detail" not in event.details


def test_a_call_with_nothing_noted_settles_as_connected_and_the_borrower_hung_up(bench):
    bench.open_call()

    bench.link.call_ended()

    assert (bench.attempt().outcome, bench.attempt().detail) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.BORROWER_HUNG_UP,
    )


def test_an_attempt_that_already_has_an_outcome_keeps_it_and_is_audited_once(bench):
    bench.open_call()
    attempts.settle_attempt(
        bench.engine, bench.audit, bench.clock, bench.attempt_id, AttemptOutcome.NO_ANSWER
    )

    bench.link.call_ended()

    assert bench.attempt().outcome is AttemptOutcome.NO_ANSWER
    assert len(audit_events(bench.engine, "call_attempt.outcome")) == 1


def test_the_handover_facts_show_the_campaign_name_the_overdue_amount_and_the_promise(bench):
    bench.open_call()
    before = bench.link.handover_facts()
    bench.link.record_promise(t2_caller(bench.engine, AARAV), DRAFT)

    after = bench.link.handover_facts()

    assert (before.campaign_name, before.overdue_paise, before.promise) == (
        LOAN_CAMPAIGN_NAME,
        3_690_000,
        None,
    )
    assert after.promise == DRAFT
