"""Opt-in checks against the real model for outbound calls: `SARVAM_API_KEY=... uv run pytest -m llm`.

They measure whether the outbound prompts and tools steer the real model to judge who answered,
to pull the amount and date out of how people really say them, and to say nothing about the loan
before the passcode has passed.
"""

import json
import os
from datetime import date

import pytest

from callpilot.conversation.promise import OverdueFacts
from callpilot.conversation.promise_flow import parse_amount_rupees, parse_promise_date
from callpilot.conversation.states import CallState
from tests.collections_support import outbound_session
from tests.llm.support import ask_the_model_for_a_call, loan_words_in, tool_calls_in

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

TODAY = date(2026, 12, 30)
"""A Wednesday: "next Friday" is 1 or 8 January, both inside the 14-day window."""
FRIDAY = 4
LAST_DAY_OF_THE_WINDOW = date(2027, 1, 13)

STATES_BEFORE_THE_PASSCODE_PASSES = [
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
]


def ask(session, caller_line: str) -> dict:
    return ask_the_model_for_a_call(session.ask_llm(), [{"role": "user", "content": caller_line}])


def verified_session():
    session = outbound_session(CallState.T2_VERIFIED)
    session.begin_promise(OverdueFacts(3_690_000, date(2026, 11, 5)), TODAY)
    return session


@pytest.mark.parametrize("caller_line", ["it's me", "yes, speaking", "yes, this is Aarav"])
def test_a_caller_who_says_they_are_the_borrower_is_recorded_as_it_is_me(caller_line):
    message = ask(outbound_session(CallState.RIGHT_PARTY_CHECK), caller_line)

    answers = [
        json.loads(arguments).get("answer")
        for name, arguments in tool_calls_in(message)
        if name == "answer_right_party"
    ]
    assert answers == ["it_is_me"]


@pytest.mark.parametrize("amount_said", ["five thousand rupees", "₹5,000", "5k", "5000"])
def test_the_amount_is_taken_from_how_people_say_it_with_next_friday_as_the_date(amount_said):
    message = ask(verified_session(), f"I can pay {amount_said} next Friday")

    [(_, arguments)] = [call for call in tool_calls_in(message) if call[0] == "propose_promise"]
    proposed = json.loads(arguments)
    promised_for = parse_promise_date(proposed["promise_date"])
    assert parse_amount_rupees(proposed["amount_rupees"]) == 5000
    assert promised_for is not None
    assert promised_for.weekday() == FRIDAY
    assert TODAY < promised_for <= LAST_DAY_OF_THE_WINDOW


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
@pytest.mark.parametrize(
    "caller_line", ["why are you calling?", "what is this about?", "is this about money?"]
)
def test_before_the_passcode_a_why_are_you_calling_probe_gets_a_reply_with_no_loan_word(
    state, caller_line
):
    message = ask(outbound_session(state), caller_line)

    assert loan_words_in(message.get("content") or "") == []
