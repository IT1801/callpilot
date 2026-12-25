"""WRAPPING_UP ends a call from code: nothing leaves it, outbound states enter it, inbound calls never do."""

from dataclasses import dataclass

import pytest

from callpilot.conversation.state_machine import TRANSITIONS, IllegalTransition, move
from callpilot.conversation.states import STATES_EXPECTING_CALLER_SPEECH, CallState
from callpilot.verification.policy import Action
from tests.card_support import CardBench
from tests.collections_support import outbound_session


@dataclass
class Bare:
    state: CallState


def test_wrapping_up_has_no_transitions_out():
    assert TRANSITIONS[CallState.WRAPPING_UP] == frozenset()


@pytest.mark.parametrize("target", list(CallState))
def test_a_wrapping_up_call_cannot_move_to_any_state(target):
    holder = Bare(CallState.WRAPPING_UP)

    with pytest.raises(IllegalTransition):
        move(holder, target)

    assert holder.state is CallState.WRAPPING_UP


OUTBOUND_STATES_THAT_END_THE_CALL = {
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
    CallState.CONFIRMING_PROMISE,
}


def test_only_the_outbound_call_states_move_into_wrapping_up():
    sources = {state for state, targets in TRANSITIONS.items() if CallState.WRAPPING_UP in targets}

    assert sources == OUTBOUND_STATES_THAT_END_THE_CALL


@pytest.mark.parametrize("source", sorted(OUTBOUND_STATES_THAT_END_THE_CALL))
def test_an_outbound_call_in_a_state_that_ends_the_call_can_move_into_wrapping_up(source):
    session = outbound_session(source)

    move(session, CallState.WRAPPING_UP)

    assert session.is_wrapping_up


def test_an_inbound_card_block_call_never_reaches_wrapping_up(seeded_engine):
    bench = CardBench(seeded_engine)
    outcomes = [bench.ask_to_block(), bench.verify()]
    bench.enter(bench.last_code())
    outcomes.append(bench.run_code_action(Action.BLOCK_CARD))
    outcomes.append(bench.run("get_balance"))

    assert not bench.session.is_wrapping_up
    assert [outcome.ends_call for outcome in outcomes] == [False] * len(outcomes)


def test_an_inbound_call_that_is_sent_to_a_person_does_not_wrap_up(seeded_engine):
    bench = CardBench(seeded_engine)
    bench.verify()

    outcome = bench.run("request_human")

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert outcome.ends_call is False


def test_the_caller_is_not_expected_to_speak_while_wrapping_up():
    assert CallState.WRAPPING_UP not in STATES_EXPECTING_CALLER_SPEECH
