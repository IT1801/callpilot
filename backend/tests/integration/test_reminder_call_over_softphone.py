"""One outbound reminder call, played end to end over /ws/softphone, from the run to a recorded promise."""

import re
from datetime import date

import pytest
from sqlmodel import Session, select

from callpilot.collections.models import CampaignStatus
from callpilot.conversation import lines
from callpilot.conversation.models import Call, CallDirection, ConsentRecord
from callpilot.conversation.outbound import AttemptOutcome
from callpilot.voice.fake_brain import FakeToolCall, demo_reply
from tests.card_support import wait_for_call_state
from tests.collections_support import (
    AARAV,
    AARAV_LOAN_ID,
    OVERDUE_STATEMENT_START,
    PROMISE_SAID,
    attempts,
    audit_rows,
    borrowers,
    campaign_status,
    outbox_bodies,
    promises,
    reminder_call,
    wait_for_run_to_end,
)
from tests.support import wait_until

OUTBOUND_OPENING = (
    "Hello, this is CallPilot, an AI assistant calling from Nova Bank. "
    "This call is recorded and transcribed for quality and security. "
    "Do you agree to continue? Please say yes or no."
)
OVERDUE_STATEMENT = (
    "Our records show an overdue amount of ₹36,900 on your Nova Bank loan, "
    "outstanding since 5 November 2026. Would you be able to make a payment, and when?"
)
READ_BACK = (
    "Just to confirm: you will pay ₹5,000 on 10 January 2027. Is that right? Please say yes or no."
)
THANKS = "Thank you. I've noted that you will pay ₹5,000 on 10 January 2027. Goodbye."


@pytest.fixture
def aarav_app(make_shared_loop_app):
    return make_shared_loop_app(llm_brain=demo_reply)


def the_call(demo) -> Call:
    with Session(demo.engine) as db:
        return db.exec(select(Call)).one()


def finish_the_call_and_the_run(demo, reminder) -> None:
    reminder.wait_for_the_server_to_hang_up()
    wait_for_run_to_end(demo, reminder.campaign_id)


# --- the whole call ---


def test_a_borrower_who_makes_a_promise_has_it_recorded_and_the_call_ends_after_the_thanks(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    assert reminder.ai_lines() == [
        OUTBOUND_OPENING,
        "Thank you. May I speak with Aarav?",
        lines.ASK_FOR_BOTH_ITEMS,
        lines.SENDING_PASSCODE,
        OVERDUE_STATEMENT,
        READ_BACK,
        THANKS,
    ]
    [promise] = promises(aarav_app)
    assert (promise.amount_rupees, promise.promised_for, promise.loan_id) == (
        5000,
        date(2027, 1, 10),
        AARAV_LOAN_ID,
    )
    assert promise.call_id == the_call(aarav_app).id


def test_the_goodbye_is_spoken_to_the_borrower_before_the_call_stops(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        audio_before_the_goodbye = reminder.call.audio_chunks

        reminder.wait_for_the_server_to_hang_up()

    assert aarav_app.services.tts.spoken_texts[-1] == THANKS
    assert reminder.call.audio_chunks > audio_before_the_goodbye
    assert reminder.ai_lines()[-1] == THANKS


def test_the_call_row_is_an_outbound_call_for_the_campaign_with_consent_and_an_end_time(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    wait_until(lambda: the_call(aarav_app).ended_at is not None, "the call to be finalised")
    call = the_call(aarav_app)
    assert call.direction is CallDirection.OUTBOUND
    assert call.campaign_id == reminder.campaign_id
    assert call.consent is ConsentRecord.AGREED
    assert call.customer_id == AARAV
    assert call.tier.value == "T2"


def test_the_attempt_is_settled_as_promise_to_pay_and_linked_to_the_call(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    [attempt] = attempts(aarav_app)
    assert attempt.outcome is AttemptOutcome.PROMISE_TO_PAY
    assert attempt.detail is None
    assert attempt.call_id == the_call(aarav_app).id


def test_after_the_promise_the_borrower_is_final_and_the_campaign_is_finished(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    [borrower] = borrowers(aarav_app, reminder.campaign_id)
    assert borrower.final_state.value == "promise_to_pay"
    assert campaign_status(aarav_app, reminder.campaign_id) == CampaignStatus.FINISHED.value


def test_the_campaign_detail_shows_the_promise_the_attempt_and_the_call(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    detail = aarav_app.client.get(f"/api/campaigns/{reminder.campaign_id}").json()
    assert detail["campaign"]["status"] == "finished"
    assert (detail["attempted"], detail["total"], detail["callsMade"]) == (1, 1, 1)
    assert detail["outcomeCounts"]["promiseToPay"] == 1
    [row] = detail["borrowers"]
    assert row["lastOutcome"] == "promise_to_pay"
    assert row["lastCallId"] == the_call(aarav_app).id
    assert row["promise"] == {
        "amountRupees": 5000,
        "promisedFor": "2027-01-10",
        "isPartial": True,
    }


def test_the_borrower_is_shown_t1_with_the_keypad_while_the_passcode_is_awaited_and_t2_after(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.give_the_verification_items()
        wait_for_call_state(reminder.call, "T1", True)
        reminder.type_the_code_from_the_text()

        wait_for_call_state(reminder.call, "T2", False)


def test_the_passcode_text_in_the_outbox_does_not_mention_a_loan_an_amount_or_a_payment(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.give_the_verification_items()
        [body] = outbox_bodies(aarav_app)

    text = re.sub(r"\d{6}", "", body).lower()
    assert "passcode" in text
    for word in ("loan", "overdue", "payment", "emi", "due", "recovery", "₹", "36"):
        assert word not in text


def test_the_overdue_statement_is_spoken_only_after_the_passcode_was_typed(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.give_the_verification_items()
        spoken_before = list(reminder.ai_lines())
        reminder.type_the_code_from_the_text()

    assert not any(OVERDUE_STATEMENT_START in line for line in spoken_before)
    assert reminder.ai_lines()[-1] == OVERDUE_STATEMENT


# --- the audit trail ---


def test_a_call_attempt_is_audited_when_dialling_starts_with_no_loan_data(aarav_app):
    with reminder_call(aarav_app) as reminder:
        [started] = audit_rows(aarav_app, "call_attempt.started")

    assert started.details == {"campaign_id": reminder.campaign_id, "customer_id": AARAV}
    assert started.call_id is None
    assert started.occurred_at_ist == "2026-12-30T15:30:00+05:30"


def test_the_attempt_outcome_is_audited_with_campaign_customer_and_outcome_only(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    [outcome] = audit_rows(aarav_app, "call_attempt.outcome")
    assert outcome.details == {
        "campaign_id": reminder.campaign_id,
        "customer_id": AARAV,
        "outcome": "promise_to_pay",
    }
    assert outcome.call_id == the_call(aarav_app).id
    assert outcome.occurred_at_ist == "2026-12-30T15:30:00+05:30"


def test_the_recorded_promise_is_audited_with_campaign_loan_amount_and_date(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("yes")
        finish_the_call_and_the_run(aarav_app, reminder)

    [recorded] = audit_rows(aarav_app, "promise.recorded")
    assert recorded.details == {
        "campaign_id": reminder.campaign_id,
        "loan_id": AARAV_LOAN_ID,
        "amount_rupees": "5000",
        "promised_for": "2027-01-10",
    }
    assert recorded.call_id == the_call(aarav_app).id
    assert recorded.occurred_at_ist == "2026-12-30T15:30:00+05:30"


# --- the model can never record a promise ---


class ModelThatTriesToRecord:
    """The language model, scripted to call a promise-recording tool at T2 on the caller's turn."""

    def __init__(self, tool_name: str):
        self._tool_name = tool_name

    def __call__(self, messages, tool_names):
        if "propose_promise" in tool_names and messages[-1].get("role") == "user":
            return FakeToolCall(
                self._tool_name, {"amount_rupees": 5000, "promise_date": "2027-01-10"}
            )
        return demo_reply(messages, tool_names)


@pytest.mark.parametrize(
    ("tool_name", "audited_as"),
    [("record_promise", "record_promise"), ("RECORD_PROMISE", "unknown")],
)
def test_a_scripted_model_call_to_record_a_promise_is_refused_audited_and_records_nothing(
    make_shared_loop_app, tool_name, audited_as
):
    demo = make_shared_loop_app(llm_brain=ModelThatTriesToRecord(tool_name))

    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.call.say("I will pay five thousand on the tenth")
        wait_until(lambda: audit_rows(demo, "tool.refused") != [], "the refusal to be audited")

    [refusal] = audit_rows(demo, "tool.refused")
    assert refusal.details == {"tool": audited_as, "call_state": "t2_verified"}
    assert promises(demo) == []
    assert audit_rows(demo, "promise.recorded") == []
    assert borrowers(demo, reminder.campaign_id)[0].final_state is None
    assert not any(line == THANKS for line in reminder.ai_lines())
