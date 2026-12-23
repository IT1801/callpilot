"""choose_card_to_block is offered, and allowed, only once the caller has passed the passcode."""

import pytest

from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for
from callpilot.verification.policy import Tier, allows
from tests.card_choice_support import AARAV_DEBIT, ChoiceBench
from tests.card_support import card_rows

CHOOSE = "choose_card_to_block"
STATES_BEFORE_THE_PASSCODE_PASSES = [
    state for state in CallState if state is not CallState.T2_VERIFIED
]


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
@pytest.mark.parametrize("has_request", [True, False])
def test_the_model_is_offered_the_choice_tool_only_in_the_fully_verified_state(state, has_request):
    assert CHOOSE not in {t.name for t in tools_for(state, has_card_block_request=has_request)}


def test_the_model_is_offered_the_choice_tool_once_the_caller_is_fully_verified():
    assert CHOOSE in {t.name for t in tools_for(CallState.T2_VERIFIED, has_card_block_request=True)}


@pytest.mark.parametrize(("tier", "allowed"), [(Tier.T0, False), (Tier.T1, False), (Tier.T2, True)])
def test_the_policy_allows_choosing_a_card_only_at_tier_two(tier, allowed):
    assert allows(CHOOSE, tier) is allowed


def test_a_t1_caller_forced_to_choose_a_card_is_refused_and_nothing_changes(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()
    bench.ask_to_block()
    assert bench.session.state is CallState.AWAITING_PASSCODE
    before = card_rows(seeded_engine)

    outcome = bench.choose("debit")

    assert outcome.say is None and "error" in outcome.result
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert card_rows(seeded_engine) == before
    assert bench.refusals == [(CHOOSE, "awaiting_passcode")]


def test_a_caller_at_t1_in_the_t1_state_is_refused_when_forced_to_choose_a_card(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()

    outcome = bench.choose("debit")

    assert "error" in outcome.result
    assert bench.refusals == [(CHOOSE, "t1_verified")]


def test_an_unverified_caller_forced_to_choose_a_card_is_refused(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")

    outcome = bench.choose("debit")

    assert "error" in outcome.result
    assert bench.refusals == [(CHOOSE, "t0_open")]


def test_a_caller_at_tier_one_is_refused_even_when_the_call_state_says_fully_verified(
    seeded_engine,
):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()
    bench.ask_to_block()
    session: CallSession = bench.session
    session.state = CallState.T2_VERIFIED

    outcome = bench.choose("debit")

    assert "error" in outcome.result
    assert card_rows(seeded_engine)[AARAV_DEBIT].block_reference is None
    assert session.state is CallState.T2_VERIFIED
    assert bench.refusals == [(CHOOSE, "t2_verified")]


def test_choosing_a_card_while_confirming_one_is_refused(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("the credit one")

    outcome = bench.choose("debit")

    assert "error" in outcome.result
    assert bench.session.card_block.card_ids == ("card-cust-aarav-credit",)


def test_a_second_refusal_in_one_turn_offers_a_person_instead_of_the_error(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()

    bench.choose("debit")
    second = bench.choose("debit")

    assert second.say is not None and "connect you to a person" in second.say
