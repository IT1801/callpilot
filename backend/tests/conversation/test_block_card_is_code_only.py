"""The block runs only when code says so, in the confirming state, for a caller who passed the passcode."""

import json

import pytest

from callpilot.banking.models import CardStatus
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action
from tests.card_support import CardBench, card_rows

DIYA_DEBIT = "card-cust-diya-debit"


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def diya_card_status(bench: CardBench) -> CardStatus:
    return card_rows(bench.engine)[DIYA_DEBIT].status


def test_the_model_calling_block_card_at_the_confirming_step_is_refused(bench):
    bench.reach_confirmation()

    outcome = bench.run("block_card")

    assert outcome.result == {"error": "That action is not available right now."}
    assert diya_card_status(bench) is CardStatus.ACTIVE


def test_the_model_calling_block_card_after_the_passcode_is_refused(bench):
    bench.reach_passcode_step()
    bench.enter(bench.last_code())
    bench.session.mark_card_block_done()
    assert bench.session.state is CallState.T2_VERIFIED

    bench.run("block_card")

    assert diya_card_status(bench) is CardStatus.ACTIVE


def test_the_model_cannot_name_the_cards_to_block_in_its_arguments(bench):
    bench.reach_confirmation()

    bench.run("block_card", card_ids=[DIYA_DEBIT])

    assert diya_card_status(bench) is CardStatus.ACTIVE


def test_a_refused_block_attempt_is_noted_with_the_state_it_happened_in(bench):
    bench.reach_confirmation()

    bench.run("block_card")

    assert bench.refusals == [("block_card", "confirming_card_block")]


def test_code_blocks_the_card_in_the_confirming_state(bench):
    bench.reach_confirmation()

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    assert outcome.result["status"] == "blocked"
    assert diya_card_status(bench) is CardStatus.BLOCKED


def test_code_cannot_block_the_card_before_the_caller_has_been_asked_to_confirm(bench):
    bench.reach_passcode_step()
    bench.enter(bench.last_code())
    bench.session.mark_card_block_done()

    bench.run_code_action(Action.BLOCK_CARD)

    assert diya_card_status(bench) is CardStatus.ACTIVE


@pytest.mark.parametrize(
    "state",
    [
        CallState.T0_OPEN,
        CallState.T1_VERIFIED,
        CallState.AWAITING_PASSCODE,
        CallState.AWAITING_HUMAN,
    ],
)
def test_code_cannot_block_the_card_in_a_state_other_than_confirming(bench, state):
    bench.ask_to_block()
    bench.session.state = state

    bench.run_code_action(Action.BLOCK_CARD)

    assert diya_card_status(bench) is CardStatus.ACTIVE


def test_code_blocking_is_refused_when_the_caller_never_reached_tier_two(bench):
    bench.reach_passcode_step()
    bench.session.state = CallState.CONFIRMING_CARD_BLOCK
    bench.session.card_block.card_ids = (DIYA_DEBIT,)

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    assert outcome.result == {"error": "That action is not available right now."}
    assert diya_card_status(bench) is CardStatus.ACTIVE


def test_the_tool_result_the_model_would_see_holds_no_card_data(bench):
    outcome = bench.ask_to_block()

    assert "6183" not in json.dumps(outcome.result)
