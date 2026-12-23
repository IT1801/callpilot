"""Once a card block is requested the model keeps collecting details; it cannot loop on it."""

import pytest

from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from tests.card_support import CardBench, audit_events


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    bench = CardBench(seeded_engine)
    bench.ask_to_block("lost")
    return bench


def test_after_the_request_the_session_offers_the_model_no_start_card_block(bench):
    offered = {tool.name for tool in bench.session.ask_llm().tools}

    assert "start_card_block" not in offered
    assert "collect_verification" in offered


def test_a_repeat_start_card_block_is_refused_and_leaves_the_collection_going(bench):
    outcome = bench.ask_to_block("lost")

    assert outcome.say is None
    assert bench.refusals == [("start_card_block", CallState.COLLECTING_VERIFICATION.value)]
    assert bench.session.state is CallState.COLLECTING_VERIFICATION
    assert len(audit_events(bench.engine, "card_block.requested")) == 1


def test_the_repeats_are_not_spoken_as_the_verify_line_again(bench):
    outcomes = [bench.ask_to_block("lost") for _ in range(2)]

    assert lines.VERIFY_BEFORE_BLOCKING not in [outcome.say for outcome in outcomes]


def test_details_given_after_a_refused_repeat_still_start_the_passcode(bench):
    bench.ask_to_block("lost")

    outcome = bench.verify()

    assert outcome.say == lines.SENDING_PASSCODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
