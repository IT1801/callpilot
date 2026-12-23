import json
from datetime import date

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.conversation.models import Call, Speaker, Tier, Turn
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.verification.check import Claim, check
from tests.support import FakeClock

BOTH_ITEMS = "date_of_birth,account_last_four"
AARAV_DATE_OF_BIRTH = date(1988, 4, 12)


class Setup:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        self.events: list[dict] = []
        self.call = CallDesk(
            engine, self.clock, AuditTrail(engine, self.clock), self.events.append
        ).open_call("cust-aarav")

    def verify(self, date_of_birth: date, last_four: str) -> None:
        with Session(self.engine) as db:
            result = check(db, "cust-aarav", Claim(date_of_birth, last_four))
        self.call.recorder.record_verification(result)

    def stored_call(self) -> Call:
        with Session(self.engine) as db:
            return db.get(Call, self.call.session.call_id)

    def audit_rows(self) -> list[AuditEvent]:
        with Session(self.engine) as db:
            return list(db.exec(select(AuditEvent).where(AuditEvent.kind == "verification.result")))


@pytest.fixture
def setup(seeded_engine) -> Setup:
    return Setup(seeded_engine)


def test_a_passed_verification_moves_the_stored_call_to_tier_t1(setup):
    setup.verify(AARAV_DATE_OF_BIRTH, "4821")

    assert setup.stored_call().tier is Tier.T1


def test_a_passed_verification_tells_listeners_the_call_was_updated(setup):
    before = len(setup.events)

    setup.verify(AARAV_DATE_OF_BIRTH, "4821")

    assert setup.events[before:] == [{"type": "call.updated", "callId": setup.call.session.call_id}]


@pytest.mark.parametrize(
    ("date_of_birth", "last_four"),
    [(date(1990, 1, 1), "4821"), (AARAV_DATE_OF_BIRTH, "0000")],
    ids=["date-wrong", "digits-wrong"],
)
def test_a_failed_verification_leaves_the_stored_call_at_tier_t0(setup, date_of_birth, last_four):
    setup.verify(date_of_birth, last_four)

    assert setup.stored_call().tier is Tier.T0


def test_a_passed_verification_is_audited_with_result_items_checked_and_ist_time(setup):
    setup.verify(AARAV_DATE_OF_BIRTH, "4821")

    [row] = setup.audit_rows()
    assert row.details == {"result": "passed", "items_checked": BOTH_ITEMS}
    assert row.call_id == setup.call.session.call_id
    assert row.occurred_at_ist == "2026-03-02T15:30:00+05:30"


def test_a_failed_verification_is_audited_with_result_and_items_checked(setup):
    setup.verify(date(1990, 1, 1), "4821")

    [row] = setup.audit_rows()
    assert row.details == {"result": "failed", "items_checked": BOTH_ITEMS}


def test_the_audit_row_is_the_same_whichever_item_was_wrong(seeded_engine):
    wrong_date, wrong_digits = Setup(seeded_engine), Setup(seeded_engine)
    wrong_date.verify(date(1990, 1, 1), "4821")
    wrong_digits.verify(AARAV_DATE_OF_BIRTH, "0000")

    assert wrong_date.audit_rows()[0].details == wrong_digits.audit_rows()[1].details


def test_audit_time_follows_the_clock_at_the_moment_of_the_check(setup):
    setup.clock.advance(hours=2)

    setup.verify(AARAV_DATE_OF_BIRTH, "4821")

    assert setup.audit_rows()[0].occurred_at_ist == "2026-03-02T17:30:00+05:30"


@pytest.mark.parametrize(
    ("date_of_birth", "last_four"),
    [(AARAV_DATE_OF_BIRTH, "4821"), (date(1990, 1, 1), "0000")],
    ids=["passed", "failed"],
)
def test_the_audit_trail_never_contains_the_values_the_caller_gave(setup, date_of_birth, last_four):
    setup.verify(date_of_birth, last_four)

    with Session(setup.engine) as db:
        everything = json.dumps(
            [row.model_dump(mode="json") for row in db.exec(select(AuditEvent))]
        )
    for value in ("1988", "04-12", "1990", "4821", "0000", "501200004821"):
        assert value not in everything


def test_a_customer_turn_stored_while_collecting_verification_is_masked(setup):
    setup.call.session.state = CallState.COLLECTING_VERIFICATION

    setup.call.recorder.record_turn(setup.call.session, Speaker.CUSTOMER, "12 April 1988, 4821")

    with Session(setup.engine) as db:
        assert [t.text for t in db.exec(select(Turn))] == ["••••"]


def stored_texts(setup: Setup) -> list[str]:
    with Session(setup.engine) as db:
        return [t.text for t in db.exec(select(Turn).order_by(Turn.id))]


def verified_session(setup: Setup):
    with Session(setup.engine) as db:
        caller = check(db, "cust-aarav", Claim(AARAV_DATE_OF_BIRTH, "4821")).caller
    setup.call.session.state = CallState.COLLECTING_VERIFICATION
    setup.call.session.mark_verified(caller)
    return setup.call.session


def test_every_customer_turn_after_a_failed_verification_is_fully_masked(setup):
    setup.call.session.state = CallState.VERIFICATION_FAILED

    setup.call.recorder.record_turn(
        setup.call.session, Speaker.CUSTOMER, "hello, what is my balance"
    )

    assert stored_texts(setup) == ["••••"]


def test_values_read_by_the_agent_are_masked_in_the_stored_turn_that_carried_them(setup):
    # A verified session applies no pattern masking, so only the exact re-mask can hide these.
    session = verified_session(setup)
    setup.call.recorder.record_turn(
        session, Speaker.CUSTOMER, "my details: 12 April 1988 and 4 8 2 1"
    )

    setup.call.tool_environment.mask_heard_values(AARAV_DATE_OF_BIRTH, "4821")

    assert stored_texts(setup) == ["my details: •••• and ••••"]


def test_re_masking_touches_only_the_most_recent_customer_turn(setup):
    recorder = setup.call.recorder
    recorder.record_turn(setup.call.session, Speaker.CUSTOMER, "I have 2 cards")
    recorder.record_turn(setup.call.session, Speaker.CUSTOMER, "it is 4821")
    recorder.mask_heard_values_in_last_customer_turn(None, "4821")
    recorder.record_turn(setup.call.session, Speaker.AI, "ok")

    assert stored_texts(setup) == ["I have 2 cards", "it is ••••", "ok"]


def test_re_masking_before_any_customer_turn_does_nothing(setup):
    setup.call.recorder.mask_heard_values_in_last_customer_turn(AARAV_DATE_OF_BIRTH, "4821")

    assert stored_texts(setup) == []


def test_an_agent_turn_echoing_the_values_before_verification_is_masked_when_stored(setup):
    setup.call.recorder.record_turn(
        setup.call.session, Speaker.AI, "Thanks, so 12 April 1988 and 4821?"
    )

    assert stored_texts(setup) == ["Thanks, so •••• and ••••?"]


def test_once_verified_the_agents_transaction_and_emi_dates_stay_readable(setup):
    spoken = "27 February 2026, Swiggy order, ₹549.00 debit. Your next EMI is due on 5 March 2026."

    setup.call.recorder.record_turn(verified_session(setup), Speaker.AI, spoken)

    assert stored_texts(setup) == [spoken]


def test_once_verified_the_callers_turns_are_stored_as_spoken(setup):
    spoken = "read my transaction from 27 February 2026 again"

    setup.call.recorder.record_turn(verified_session(setup), Speaker.CUSTOMER, spoken)

    assert stored_texts(setup) == [spoken]


@pytest.mark.parametrize("run_together", ["12041988", "19880412"])
def test_a_run_together_date_of_birth_volunteered_before_verification_is_stored_masked(
    setup, run_together
):
    setup.call.recorder.record_turn(
        setup.call.session, Speaker.CUSTOMER, f"balance please, born {run_together}, last four 4821"
    )

    [stored] = stored_texts(setup)
    assert "1204" not in stored and "1988" not in stored and "4821" not in stored
    assert stored.startswith("balance please, born ")


def test_a_ten_digit_account_number_volunteered_before_verification_is_stored_as_the_masked_form(
    setup,
):
    setup.call.recorder.record_turn(setup.call.session, Speaker.CUSTOMER, "it is 9876543210")

    assert stored_texts(setup) == ["it is XXXX 3210"]


def test_a_verified_callers_run_together_numbers_are_stored_as_spoken(setup):
    spoken = "I paid 12345678 rupees"

    setup.call.recorder.record_turn(verified_session(setup), Speaker.CUSTOMER, spoken)

    assert stored_texts(setup) == [spoken]
