"""Before the caller passes the passcode, nothing the model sees or says holds card data."""

import json
import re

import pytest

from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for
from tests.card_choice_support import ChoiceBench

CARD_DATA = re.compile(r"3052|7716|debit card|credit card|\bending\b", re.IGNORECASE)
STATES_BEFORE_THE_PASSCODE_PASSES = [
    CallState.T0_OPEN,
    CallState.COLLECTING_VERIFICATION,
    CallState.T1_VERIFIED,
    CallState.AWAITING_PASSCODE,
]


def everything_the_model_gets(state: CallState, has_request: bool) -> str:
    tools = tools_for(state, has_card_block_request=has_request)
    return system_prompt_for(state) + json.dumps(
        [(t.name, t.description, t.properties) for t in tools]
    )


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
@pytest.mark.parametrize("has_request", [True, False])
def test_no_prompt_or_tool_description_before_the_passcode_mentions_a_cardholders_cards(
    state, has_request
):
    assert CARD_DATA.search(everything_the_model_gets(state, has_request)) is None


def test_the_results_of_every_tool_run_before_the_passcode_carry_no_card_data(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    results = [
        bench.verify().result,
        bench.run("get_balance").result,
        bench.run("get_recent_transactions").result,
        bench.ask_to_block("lost").result,
    ]

    assert "sending_passcode" in json.dumps(results)
    assert CARD_DATA.search(json.dumps(results)) is None


def test_asking_to_block_before_verification_neither_confirms_nor_denies_a_card(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-rohan")

    said = bench.ask_to_block("lost").say

    assert CARD_DATA.search(said) is None
    for hint in ["4469", "blocked", "no active card", "you have"]:
        assert hint not in said.lower()


def test_the_agent_says_the_same_before_verification_to_a_caller_with_cards_and_one_without(
    seeded_engine,
):
    with_cards = ChoiceBench(seeded_engine, "cust-aarav").ask_to_block("lost").say
    without_cards = ChoiceBench(seeded_engine, "cust-rohan").ask_to_block("lost").say

    assert with_cards == without_cards


def test_the_spoken_passcode_step_says_nothing_about_cards(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.ask_to_block("lost")

    said = bench.verify().say

    assert said and CARD_DATA.search(said) is None
