"""The offline stand-in for the language model chooses the same tools a real model should on an outbound call."""

import pytest

from callpilot.conversation.outbound_tools import outbound_tools_for
from callpilot.conversation.states import CallState
from callpilot.voice.fake_brain import FakeToolCall, demo_reply


def choose(state: CallState, said: str):
    tool_names = [tool.name for tool in outbound_tools_for(state)]
    return demo_reply([{"role": "user", "content": said}], tool_names)


@pytest.mark.parametrize(
    "said", ["can I speak to a person please", "put me through to a human", "get me a supervisor"]
)
def test_a_request_for_a_person_while_checking_who_answered_asks_for_a_person(said):
    assert choose(CallState.RIGHT_PARTY_CHECK, said) == FakeToolCall("request_human")


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("it's me", "it_is_me"),
        ("wrong number", "wrong_number"),
        ("she's out right now", "not_available"),
        ("I'm his wife", "third_party"),
        ("hmm", "unclear"),
    ],
)
def test_the_right_party_answers_are_still_sorted_as_before(said, answer):
    assert choose(CallState.RIGHT_PARTY_CHECK, said) == FakeToolCall(
        "answer_right_party", {"answer": answer}
    )


@pytest.mark.parametrize(
    ("said", "amount", "date_text"),
    [
        ("5000 next friday", 5000, "next friday"),
        ("5k on the 10th", 5000, "the 10th"),
        ("5000 tomorrow", 5000, "tomorrow"),
        ("12,500 by 2027-01-10", 12500, "2027-01-10"),
    ],
)
def test_an_amount_with_a_date_in_any_form_becomes_a_promise_proposal(said, amount, date_text):
    call = choose(CallState.T2_VERIFIED, said)

    assert call == FakeToolCall(
        "propose_promise", {"amount_rupees": amount, "promise_date": date_text}
    )


@pytest.mark.parametrize("said", ["I can't commit to that", "I cannot commit", "not sure when"])
def test_a_borrower_who_cannot_commit_is_declined_for_cannot_commit(said):
    assert choose(CallState.T2_VERIFIED, said) == FakeToolCall(
        "decline_to_promise", {"reason": "cannot_commit"}
    )


@pytest.mark.parametrize("said", ["not a good time", "this is a bad time", "I'm busy right now"])
def test_a_borrower_with_no_time_is_declined_for_bad_time(said):
    assert choose(CallState.T2_VERIFIED, said) == FakeToolCall(
        "decline_to_promise", {"reason": "bad_time"}
    )


def test_a_why_question_after_the_borrower_is_known_asks_for_the_purpose_tool():
    assert choose(CallState.COLLECTING_VERIFICATION, "why are you calling") == FakeToolCall(
        "ask_call_purpose"
    )
