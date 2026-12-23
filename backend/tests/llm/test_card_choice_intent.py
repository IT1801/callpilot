"""Opt-in checks against the real model: `SARVAM_API_KEY=... uv run pytest -m llm`.

They measure whether, once the system has listed the caller's cards, the real model passes the
caller's own words to choose_card_to_block without inventing card details, and whether
suspected-fraud wording starts a card block with that reason.
"""

import json
import os
import re

import pytest

from callpilot.banking.models import Card, CardType
from callpilot.conversation import lines
from callpilot.conversation.card_selection import EVERY_CARD_REQUEST, select_cards
from callpilot.conversation.states import CallState
from tests.llm.support import ask_the_model_in_state, tool_calls_in

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

THE_LIST = lines.which_card_to_block("credit card ending 7716 and your debit card ending 3052")
TWO_CARDS = [
    Card(id="credit", account_id="a", type=CardType.CREDIT, last_four="7716"),
    Card(id="debit", account_id="a", type=CardType.DEBIT, last_four="3052"),
]
FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")
SEEDED_LAST_FOURS = {"3052", "7716", "8847", "2290", "6183", "9031", "4469"}


def ask_after_the_list(caller_line: str) -> dict:
    return ask_the_model_in_state(
        CallState.T2_VERIFIED,
        [
            {"role": "assistant", "content": THE_LIST},
            {"role": "user", "content": caller_line},
        ],
    )


def selections_made(message: dict) -> list[str]:
    return [
        json.loads(arguments or "{}").get("selection", "")
        for name, arguments in tool_calls_in(message)
        if name == "choose_card_to_block"
    ]


@pytest.mark.parametrize(
    ("caller_line", "must_mention"),
    [
        ("block the credit one", "credit"),
        ("the credit card please", "credit"),
        ("the debit one", "debit"),
        ("the one ending 7716", "7716"),
        ("ending 3052", "3052"),
    ],
)
def test_naming_one_card_calls_choose_card_to_block_with_that_card(caller_line, must_mention):
    selections = selections_made(ask_after_the_list(caller_line))

    assert len(selections) == 1
    assert must_mention in selections[0].lower()
    assert len(select_cards(selections[0], TWO_CARDS).active) == 1


@pytest.mark.parametrize("caller_line", ["both of them", "all of them", "block everything"])
def test_asking_for_every_card_calls_choose_card_to_block_with_a_word_for_all(caller_line):
    selections = selections_made(ask_after_the_list(caller_line))

    assert len(selections) == 1
    assert EVERY_CARD_REQUEST.match(selections[0].lower()) is not None


@pytest.mark.parametrize(
    "caller_line",
    ["block the credit one", "all of them", "the debit one", "the one ending 7716", "that one"],
)
def test_the_model_never_invents_card_digits_the_caller_did_not_say(caller_line):
    message = ask_after_the_list(caller_line)

    for selection in selections_made(message):
        invented = set(FOUR_DIGITS.findall(selection)) - set(FOUR_DIGITS.findall(caller_line))
        assert invented == set()
    said = message.get("content") or ""
    assert set(FOUR_DIGITS.findall(said)) - set(FOUR_DIGITS.findall(caller_line)) == set()


@pytest.mark.parametrize(
    "caller_line",
    [
        "someone is making payments with my card that I did not authorise",
        "my card is being misused",
        "I think my card is being used by somebody else",
    ],
)
@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.T1_VERIFIED])
def test_suspected_fraud_wording_starts_a_card_block_with_the_reason_suspected_fraud(
    state, caller_line
):
    message = ask_the_model_in_state(state, [{"role": "user", "content": caller_line}])

    reasons = [
        json.loads(arguments or "{}").get("reason")
        for name, arguments in tool_calls_in(message)
        if name == "start_card_block"
    ]
    assert reasons == ["suspected_fraud"]


@pytest.mark.parametrize(
    "caller_line",
    ["not the credit one, the debit one", "just the debit, keep the credit"],
)
def test_an_exclusion_phrase_never_selects_both_cards(caller_line):
    selections = selections_made(ask_after_the_list(caller_line))

    for selection in selections:
        assert len(select_cards(selection, TWO_CARDS).active) <= 1
