"""Outbound calls follow their own path through the states: they never sit at T0 or T1."""

from dataclasses import dataclass

import pytest

from callpilot.conversation.models import CallDirection
from callpilot.conversation.session import CallSession
from callpilot.conversation.state_machine import TRANSITIONS, IllegalTransition, move
from callpilot.conversation.states import CallState
from tests.collections_support import outbound_session

OUTBOUND_PATH = [
    CallState.CONSENT,
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
    CallState.CONFIRMING_PROMISE,
    CallState.WRAPPING_UP,
]


@pytest.mark.parametrize("target", [CallState.T0_OPEN, CallState.T1_VERIFIED])
@pytest.mark.parametrize("source", list(CallState))
def test_an_outbound_session_refuses_to_move_to_t0_or_t1(source, target):
    session = outbound_session(source)

    with pytest.raises(IllegalTransition):
        move(session, target)

    assert session.state is source


@pytest.mark.parametrize("target", [CallState.T0_OPEN, CallState.T1_VERIFIED])
def test_the_refusal_applies_even_where_the_shared_table_allows_the_move(target):
    sources_allowed_by_table = [s for s, targets in TRANSITIONS.items() if target in targets]
    assert sources_allowed_by_table

    for source in sources_allowed_by_table:
        session = outbound_session(source)
        with pytest.raises(IllegalTransition):
            move(session, target)


def test_an_inbound_session_still_moves_through_t0_and_t1():
    inbound = CallSession(call_id="c", customer_id="cust-aarav")

    move(inbound, CallState.T0_OPEN)
    move(inbound, CallState.COLLECTING_VERIFICATION)
    move(inbound, CallState.T1_VERIFIED)

    assert inbound.state is CallState.T1_VERIFIED
    assert inbound.direction is CallDirection.INBOUND


def test_an_outbound_call_can_walk_from_consent_to_wrapping_up_by_its_own_path():
    session = outbound_session(OUTBOUND_PATH[0])

    for step in OUTBOUND_PATH[1:]:
        move(session, step)

    assert session.state is CallState.WRAPPING_UP


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (CallState.CONSENT, CallState.AWAITING_HUMAN),
        (CallState.RIGHT_PARTY_CHECK, CallState.AWAITING_HUMAN),
        (CallState.CONFIRMING_PROMISE, CallState.T2_VERIFIED),
        (CallState.CONFIRMING_PROMISE, CallState.AWAITING_HUMAN),
        (CallState.T2_VERIFIED, CallState.CONFIRMING_PROMISE),
    ],
)
def test_the_outbound_call_can_reach_a_person_and_return_from_a_declined_read_back(source, target):
    session = outbound_session(source)

    move(session, target)

    assert session.state is target


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (CallState.RIGHT_PARTY_CHECK, CallState.T2_VERIFIED),
        (CallState.RIGHT_PARTY_CHECK, CallState.AWAITING_PASSCODE),
        (CallState.COLLECTING_VERIFICATION, CallState.T2_VERIFIED),
        (CallState.AWAITING_PASSCODE, CallState.CONFIRMING_PROMISE),
        (CallState.CONSENT, CallState.CONFIRMING_PROMISE),
        (CallState.CONFIRMING_PROMISE, CallState.AWAITING_PASSCODE),
    ],
)
def test_an_outbound_call_cannot_skip_a_verification_step(source, target):
    session = outbound_session(source)

    with pytest.raises(IllegalTransition):
        move(session, target)


def test_the_right_party_check_can_only_be_entered_from_consent():
    entering = [
        state for state, targets in TRANSITIONS.items() if CallState.RIGHT_PARTY_CHECK in targets
    ]

    assert entering == [CallState.CONSENT]


INBOUND_REFUSED = [CallState.RIGHT_PARTY_CHECK, CallState.CONFIRMING_PROMISE, CallState.WRAPPING_UP]


@pytest.mark.parametrize("target", INBOUND_REFUSED)
@pytest.mark.parametrize("source", list(CallState))
def test_an_inbound_session_refuses_to_move_to_an_outbound_only_state(source, target):
    session = CallSession(call_id="c", customer_id="cust-aarav", state=source)

    with pytest.raises(IllegalTransition):
        move(session, target)

    assert session.state is source


@pytest.mark.parametrize("target", INBOUND_REFUSED)
def test_the_inbound_refusal_applies_even_where_the_shared_table_allows_the_move(target):
    sources_allowed_by_table = [s for s, targets in TRANSITIONS.items() if target in targets]
    assert sources_allowed_by_table

    for source in sources_allowed_by_table:
        session = CallSession(call_id="c", customer_id="cust-aarav", state=source)
        with pytest.raises(IllegalTransition):
            move(session, target)


@pytest.mark.parametrize("source", [CallState.T2_VERIFIED, CallState.AWAITING_PASSCODE])
def test_wrapping_up_an_inbound_session_raises_and_leaves_the_state_alone(source):
    session = CallSession(call_id="c", customer_id="cust-aarav", state=source)

    with pytest.raises(IllegalTransition):
        session.wrap_up()

    assert session.state is source
    assert not session.is_wrapping_up


def test_wrapping_up_an_outbound_session_ends_the_call():
    session = outbound_session(CallState.T2_VERIFIED)

    session.wrap_up()

    assert session.is_wrapping_up


def test_an_object_without_a_direction_is_not_guarded_by_either_direction_list():
    @dataclass
    class Bare:
        state: CallState

    for source, target in [
        (CallState.CONSENT, CallState.T0_OPEN),
        (CallState.CONSENT, CallState.RIGHT_PARTY_CHECK),
        (CallState.T2_VERIFIED, CallState.WRAPPING_UP),
        (CallState.T2_VERIFIED, CallState.CONFIRMING_PROMISE),
        (CallState.COLLECTING_VERIFICATION, CallState.T1_VERIFIED),
    ]:
        holder = Bare(source)
        move(holder, target)
        assert holder.state is target
