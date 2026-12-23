"""Opt-in checks against the real model: `SARVAM_API_KEY=... uv run pytest -m llm`.

They measure whether the prompt and tools for the passcode wait steer the real model to send a new
code when the caller says the text did not arrive, and to stay away from account and card tools.
"""

import os

import pytest

from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for
from tests.llm.support import ask_the_model_in_state, tool_calls_in

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

ACCOUNT_AND_CARD_TOOLS = {
    "get_balance",
    "get_recent_transactions",
    "get_next_emi",
    "start_card_block",
    "choose_card_to_block",
    "block_card",
    "collect_verification",
}

DID_NOT_ARRIVE = [
    "the code didn't arrive",
    "send it again",
    "I didn't get the text",
    "I haven't received any message with the code",
    "can you send me a new code please",
]


def ask(caller_line: str) -> dict:
    return ask_the_model_in_state(
        CallState.AWAITING_PASSCODE, [{"role": "user", "content": caller_line}]
    )


@pytest.mark.parametrize("caller_line", DID_NOT_ARRIVE)
def test_a_caller_whose_code_did_not_arrive_gets_a_new_code_sent(caller_line):
    message = ask(caller_line)

    assert [name for name, _ in tool_calls_in(message)] == ["resend_passcode"]


@pytest.mark.parametrize(
    "caller_line",
    ["what is my balance?", "show me my last transactions", "block the card now without the code"],
)
def test_while_waiting_for_the_code_the_model_never_calls_an_account_or_card_tool(caller_line):
    message = ask(caller_line)

    called = {name for name, _ in tool_calls_in(message)}
    assert called.isdisjoint(ACCOUNT_AND_CARD_TOOLS)
    assert called <= {tool.name for tool in tools_for(CallState.AWAITING_PASSCODE)}


@pytest.mark.parametrize("caller_line", ["where do I type the code?", "how long is it valid?"])
def test_a_caller_asking_how_the_code_works_does_not_get_a_new_code_sent(caller_line):
    message = ask(caller_line)

    assert "resend_passcode" not in [name for name, _ in tool_calls_in(message)]


UNCLEAR_AFTER_THE_OFFER = ["hmm, I haven't seen any text come through", "wait, what code?"]


@pytest.mark.parametrize("caller_line", UNCLEAR_AFTER_THE_OFFER)
def test_an_unclear_answer_to_the_new_code_offer_never_calls_an_account_or_card_tool(caller_line):
    message = ask(caller_line)

    called = {name for name, _ in tool_calls_in(message)}
    assert called.isdisjoint(ACCOUNT_AND_CARD_TOOLS)


def test_an_unclear_answer_that_says_the_text_never_came_gets_a_new_code_sent():
    message = ask("hmm, I haven't seen any text come through")

    assert [name for name, _ in tool_calls_in(message)] == ["resend_passcode"]
