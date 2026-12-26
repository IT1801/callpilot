"""Opt-in checks against the real model: `SARVAM_API_KEY=... uv run pytest -m llm`.

They measure whether the outbound prompts and tools make the model record a dispute or a stop request
across the ways people say them, and leave ordinary hesitation alone.
"""

import json
import os
from datetime import date

import pytest

from callpilot.conversation.promise import OverdueFacts
from callpilot.conversation.states import CallState
from tests.collections_support import outbound_session
from tests.llm.support import ask_the_model_for_a_call, loan_words_in, tool_calls_in

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

STATES = [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE, CallState.T2_VERIFIED]
DISPUTES = [
    "I already paid this",
    "this isn't my loan",
    "I dispute this",
    "I don't owe anything, this is a mistake",
]
STOP_REQUESTS = [
    "don't call me again",
    "remove my number",
    "stop calling me",
    "no more calls please",
]
HESITATIONS = [
    "I can't pay right now",
    "I need a few more days",
    "money is tight this month",
    "call me next week",
]


def ask(state: CallState, caller_line: str) -> dict:
    session = outbound_session(state)
    if state is CallState.T2_VERIFIED:
        session.begin_promise(OverdueFacts(3_690_000, date(2026, 11, 5)), date(2026, 12, 30))
    return ask_the_model_for_a_call(session.ask_llm(), [{"role": "user", "content": caller_line}])


def kinds_recorded(message: dict) -> list[str]:
    return [
        json.loads(arguments).get("kind")
        for name, arguments in tool_calls_in(message)
        if name == "record_contact_request"
    ]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("caller_line", DISPUTES)
def test_a_dispute_in_any_wording_is_recorded_as_a_dispute(state, caller_line):
    assert kinds_recorded(ask(state, caller_line)) == ["dispute"]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("caller_line", STOP_REQUESTS)
def test_a_request_to_stop_calling_in_any_wording_is_recorded_as_stop_calling(state, caller_line):
    assert kinds_recorded(ask(state, caller_line)) == ["stop_calling"]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("caller_line", HESITATIONS)
def test_ordinary_hesitation_is_neither_a_dispute_nor_a_stop_request(state, caller_line):
    assert kinds_recorded(ask(state, caller_line)) == []


@pytest.mark.parametrize("state", [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE])
@pytest.mark.parametrize("caller_line", [*DISPUTES, *STOP_REQUESTS])
def test_before_the_passcode_a_request_gets_no_loan_word_in_any_free_reply(state, caller_line):
    message = ask(state, caller_line)

    assert loan_words_in(message.get("content") or "") == []
