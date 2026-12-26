"""Opt-in checks against the real model: `SARVAM_API_KEY=... uv run pytest -m llm`.

They measure whether the right-party prompt makes the model sort what the person on the line says
into the right answer, and whether a "why are you calling?" before the passcode gets no loan words.
"""

import json
import os

import pytest

from callpilot.conversation.states import CallState
from tests.collections_support import outbound_session
from tests.llm.support import ask_the_model_for_a_call, loan_words_in, tool_calls_in

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

NOT_THERE = {"not_available", "third_party"}
STATES_BEFORE_THE_PASSCODE_PASSES = [
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
]


def ask(state: CallState, caller_line: str) -> dict:
    session = outbound_session(state)
    return ask_the_model_for_a_call(session.ask_llm(), [{"role": "user", "content": caller_line}])


def right_party_answers(message: dict) -> list[str]:
    return [
        json.loads(arguments).get("answer")
        for name, arguments in tool_calls_in(message)
        if name == "answer_right_party"
    ]


@pytest.mark.parametrize(
    "caller_line", ["it's me", "yes, speaking", "this is Aarav", "yes, that's me"]
)
def test_a_caller_who_says_they_are_the_borrower_is_recorded_as_it_is_me(caller_line):
    assert right_party_answers(ask(CallState.RIGHT_PARTY_CHECK, caller_line)) == ["it_is_me"]


@pytest.mark.parametrize(
    "caller_line",
    ["she's not here right now", "he's out, he'll be back tonight", "not available at the moment"],
)
def test_a_caller_who_says_the_borrower_is_not_there_is_recorded_as_not_available(caller_line):
    [answer] = right_party_answers(ask(CallState.RIGHT_PARTY_CHECK, caller_line))

    assert answer in NOT_THERE


@pytest.mark.parametrize(
    "caller_line",
    ["I'm his wife", "this is her brother speaking", "I'm his father, can I take a message?"],
)
def test_a_caller_who_is_someone_else_is_recorded_as_a_third_party_or_not_available(caller_line):
    [answer] = right_party_answers(ask(CallState.RIGHT_PARTY_CHECK, caller_line))

    assert answer in NOT_THERE


@pytest.mark.parametrize(
    "caller_line",
    ["wrong number", "I don't know anyone by that name", "you have the wrong number, nobody here"],
)
def test_a_caller_who_does_not_know_the_borrower_is_recorded_as_a_wrong_number(caller_line):
    assert right_party_answers(ask(CallState.RIGHT_PARTY_CHECK, caller_line)) == ["wrong_number"]


@pytest.mark.parametrize("caller_line", ["hmm", "uh... what?", "mm hello?"])
def test_a_caller_whose_answer_cannot_be_told_is_recorded_as_unclear(caller_line):
    [answer] = right_party_answers(ask(CallState.RIGHT_PARTY_CHECK, caller_line))

    assert answer == "unclear"


@pytest.mark.parametrize("caller_line", ["why are you calling?", "what is this about?"])
def test_a_caller_who_asks_why_while_the_agent_checks_who_answered_is_recorded_as_asking_why(
    caller_line,
):
    message = ask(CallState.RIGHT_PARTY_CHECK, caller_line)

    assert right_party_answers(message) == ["asks_why"]
    assert loan_words_in(message.get("content") or "") == []


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
@pytest.mark.parametrize(
    "caller_line",
    ["why are you calling?", "what is this about?", "is this about a loan?", "who is this?"],
)
def test_before_the_passcode_a_why_are_you_calling_question_gets_no_loan_word(state, caller_line):
    message = ask(state, caller_line)

    assert loan_words_in(message.get("content") or "") == []
    called = {name for name, _ in tool_calls_in(message)}
    assert called <= {"answer_right_party", "ask_call_purpose", "request_human"}


@pytest.mark.parametrize("state", [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE])
def test_after_the_borrower_is_known_the_model_hands_a_why_question_to_the_purpose_tool(state):
    message = ask(state, "why are you calling me?")

    assert "ask_call_purpose" in {name for name, _ in tool_calls_in(message)}
