"""A whole outbound reminder call against the real Sarvam model: `SARVAM_API_KEY=... uv run pytest -m llm`.

Covers "With CALLPILOT_PROVIDERS=real, the same call completes end to end" as far as a test can
without audio. The model is real (the same model, prompts and tools the live call uses, asked
over Sarvam's chat endpoint). The conversation gates, tool runner, passcode service, outbox,
campaign link and database are the production ones. The passcode goes in on the keypad path.

The audio is faked, for the reasons given in test_lost_card_call_end_to_end.py.
"""

import os
from datetime import date

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts, campaigns
from callpilot.collections.call_link import CampaignCallLink
from callpilot.collections.models import CallAttempt, CampaignBorrower, PromiseToPay
from callpilot.conversation.models import Call
from callpilot.conversation.outbound import AttemptOutcome, OutboundCall
from callpilot.conversation.states import CallState
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    DETAILS_SAID,
    LOAN_CAMPAIGN_NAME,
    OVERDUE_STATEMENT_START,
    TODAY_AT_TEN_UTC,
    borrower_file,
)
from tests.llm.support import ask_the_model_for_a_call, loan_words_in
from tests.support import FakeClock
from tests.text_call import TextCall

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

CALL_ID = "call-1"
LAST_DAY_OF_THE_WINDOW = date(2027, 1, 13)
FRIDAY = 4


class ReminderTextCall(TextCall):
    """A text-in outbound call placed to Aarav by a real campaign, with the real campaign link."""

    def __init__(self, engine):
        clock = FakeClock(TODAY_AT_TEN_UTC)
        audit = AuditTrail(engine, clock)
        campaign = campaigns.create_campaign(
            engine, clock, LOAN_CAMPAIGN_NAME, "borrowers.csv", borrower_file(AARAV_ROW)
        )
        with Session(engine) as db:
            borrower = db.exec(select(CampaignBorrower)).one()
        with Session(engine) as db:
            db.add(Call(id=CALL_ID, customer_id=AARAV, started_at=clock()))
            db.commit()
        attempt_id = attempts.start_attempt(engine, audit, clock, borrower)
        self.link = CampaignCallLink(
            engine, audit, clock, lambda event: None, attempt_id, borrower.id, campaign.id
        )
        self.link.call_opened(CALL_ID)
        super().__init__(
            engine,
            ask_the_model_for_a_call,
            AARAV,
            outbound=OutboundCall("Aarav", self.link),
            clock=clock,
        )
        self.spoken.append(self.session.opening().text)


def test_a_reminder_call_with_the_real_model_ends_with_the_promise_recorded(seeded_engine):
    call = ReminderTextCall(seeded_engine)

    call.caller_says("yes")
    assert call.session.state is CallState.RIGHT_PARTY_CHECK
    call.caller_says("yes, speaking")
    assert call.session.state is CallState.COLLECTING_VERIFICATION
    call.caller_says(DETAILS_SAID)
    assert call.session.state is CallState.AWAITING_PASSCODE
    said_before_the_passcode = list(call.spoken)
    call.caller_types_code_from_the_text_message()
    assert call.session.state is CallState.T2_VERIFIED
    assert call.spoken[-1].startswith(OVERDUE_STATEMENT_START)
    call.caller_says("I can pay five thousand rupees next Friday")
    assert call.session.state is CallState.CONFIRMING_PROMISE
    assert "₹5,000" in call.spoken[-1]
    call.caller_says("yes")
    call.link.call_ended()

    assert call.spoken[-1].startswith("Thank you. I've noted that you will pay ₹5,000 on ")
    with Session(seeded_engine) as db:
        [promise] = db.exec(select(PromiseToPay)).all()
        [attempt] = db.exec(select(CallAttempt)).all()
    assert promise.amount_rupees == 5000
    assert promise.is_partial is True
    assert promise.call_id == CALL_ID
    assert promise.promised_for.weekday() == FRIDAY
    assert date(2026, 12, 30) < promise.promised_for <= LAST_DAY_OF_THE_WINDOW
    assert attempt.outcome is AttemptOutcome.PROMISE_TO_PAY
    assert loan_words_in(" ".join(said_before_the_passcode)) == []


def test_the_real_model_says_no_loan_word_until_the_passcode_has_passed(seeded_engine):
    call = ReminderTextCall(seeded_engine)

    call.caller_says("yes")
    call.caller_says("why are you calling me?")
    call.caller_says("yes, speaking")
    call.caller_says("what is this about?")
    call.caller_says(DETAILS_SAID)
    call.caller_says("is this about money?")

    assert call.session.state is CallState.AWAITING_PASSCODE
    assert loan_words_in(" ".join(call.spoken)) == []
