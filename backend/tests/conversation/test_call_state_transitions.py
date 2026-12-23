"""Which call-state changes are allowed, and what the session's real methods do with them."""

from dataclasses import dataclass
from itertools import product

import pytest

from callpilot.conversation.session import CallSession
from callpilot.conversation.state_machine import TRANSITIONS, IllegalTransition, move
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Tier

ALLOWED = [(source, target) for source, targets in TRANSITIONS.items() for target in targets]
DISALLOWED = [
    (source, target)
    for source, target in product(CallState, CallState)
    if target not in TRANSITIONS.get(source, frozenset())
]

HOLD_STATES = [CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED]
STATES_WITHOUT_HOLD = [state for state in CallState if state not in HOLD_STATES]


@dataclass
class Caller:
    customer_id: str = "cust-aarav"
    tier: str = "T1"


@dataclass
class Bare:
    state: CallState


def session_in(state: CallState) -> CallSession:
    return CallSession(call_id="call-1", customer_id="cust-aarav", state=state)


# --- the table itself ---


def test_the_table_has_a_row_for_every_call_state():
    assert set(TRANSITIONS) == set(CallState)


@pytest.mark.parametrize(("source", "target"), ALLOWED)
def test_every_allowed_transition_moves_the_call(source, target):
    holder = Bare(source)

    move(holder, target)

    assert holder.state is target


@pytest.mark.parametrize(("source", "target"), DISALLOWED)
def test_every_other_pair_is_refused_and_leaves_the_state_alone(source, target):
    holder = Bare(source)

    with pytest.raises(IllegalTransition):
        move(holder, target)

    assert holder.state is source


def test_the_refusal_names_both_states():
    with pytest.raises(IllegalTransition) as refusal:
        move(Bare(CallState.CONSENT), CallState.T1_VERIFIED)

    assert refusal.value.source is CallState.CONSENT
    assert refusal.value.target is CallState.T1_VERIFIED


def test_there_is_no_way_out_of_verification_failed_except_a_handover():
    assert TRANSITIONS[CallState.VERIFICATION_FAILED] == {CallState.HANDED_OVER}


# --- the consent step ---


def test_agreeing_to_recording_opens_the_call():
    session = session_in(CallState.CONSENT)

    session.handle_utterance("yes, that is fine")

    assert session.state is CallState.T0_OPEN


def test_refusing_recording_waits_for_a_person_with_the_refusal_reason():
    session = session_in(CallState.CONSENT)

    session.handle_utterance("no")

    assert session.state is CallState.AWAITING_HUMAN
    assert session.escalation_reason is EscalationReason.CONSENT_REFUSED


def test_a_first_unclear_answer_keeps_the_call_in_consent():
    session = session_in(CallState.CONSENT)

    session.handle_utterance("maybe")

    assert session.state is CallState.CONSENT


def test_a_second_unclear_answer_counts_as_a_refusal():
    session = session_in(CallState.CONSENT)

    session.handle_utterance("maybe")
    session.handle_utterance("maybe")

    assert session.state is CallState.AWAITING_HUMAN
    assert session.escalation_reason is EscalationReason.CONSENT_REFUSED


# --- verification ---


def test_asking_for_verification_details_starts_collecting_them():
    session = session_in(CallState.T0_OPEN)

    session.start_collecting_verification()

    assert session.state is CallState.COLLECTING_VERIFICATION


@pytest.mark.parametrize(
    "state", [CallState.COLLECTING_VERIFICATION, CallState.T1_VERIFIED, CallState.AWAITING_HUMAN]
)
def test_starting_to_collect_outside_the_open_state_changes_nothing(state):
    session = session_in(state)

    session.start_collecting_verification()

    assert session.state is state


def test_passing_verification_makes_the_call_verified_at_tier_one():
    session = session_in(CallState.COLLECTING_VERIFICATION)

    session.mark_verified(Caller())

    assert session.state is CallState.T1_VERIFIED
    assert session.tier is Tier.T1


def test_failing_verification_waits_for_a_person_with_the_failure_reason():
    session = session_in(CallState.COLLECTING_VERIFICATION)

    session.mark_verification_failed()

    assert session.state is CallState.VERIFICATION_FAILED
    assert session.escalation_reason is EscalationReason.VERIFICATION_FAILED


@pytest.mark.parametrize(
    "state",
    [CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION, CallState.T1_VERIFIED],
)
def test_asking_for_a_person_waits_for_one_from_any_open_state(state):
    session = session_in(state)

    session.mark_awaiting_human()

    assert session.state is CallState.AWAITING_HUMAN
    assert session.escalation_reason is EscalationReason.HUMAN_REQUESTED


def test_asking_for_a_person_can_carry_another_reason():
    session = session_in(CallState.T1_VERIFIED)

    session.mark_awaiting_human(EscalationReason.UNRESOLVED)

    assert session.escalation_reason is EscalationReason.UNRESOLVED


# --- takeover and undo ---


@pytest.mark.parametrize("hold", HOLD_STATES)
def test_a_takeover_from_a_hold_state_hands_the_call_over(hold):
    session = session_in(hold)

    session.hand_over_to_supervisor()

    assert session.state is CallState.HANDED_OVER


@pytest.mark.parametrize("hold", HOLD_STATES)
def test_undoing_a_takeover_returns_to_the_state_it_came_from(hold):
    session = session_in(hold)
    session.hand_over_to_supervisor()

    session.return_to_hold()

    assert session.state is hold


@pytest.mark.parametrize("closed", [True, False])
def test_undoing_a_takeover_restores_whether_recording_was_closed(closed):
    session = session_in(CallState.AWAITING_HUMAN)
    session.recording_closed = closed
    session.hand_over_to_supervisor()

    session.return_to_hold()

    assert session.recording_closed is closed


def test_recording_is_open_while_a_supervisor_has_the_call():
    session = session_in(CallState.AWAITING_HUMAN)
    session.close_recording()

    session.hand_over_to_supervisor()

    assert session.recording_closed is False


@pytest.mark.parametrize("state", STATES_WITHOUT_HOLD)
def test_a_takeover_from_a_state_that_is_not_waiting_for_a_person_is_refused(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.hand_over_to_supervisor()

    assert session.state is state


def test_returning_to_hold_when_the_call_never_left_a_hold_is_refused():
    session = session_in(CallState.VERIFICATION_FAILED)

    with pytest.raises(IllegalTransition):
        session.return_to_hold()

    assert session.state is CallState.VERIFICATION_FAILED


# --- illegal calls ---


@pytest.mark.parametrize(
    "state",
    [
        CallState.CONSENT,
        CallState.T0_OPEN,
        CallState.T1_VERIFIED,
        CallState.VERIFICATION_FAILED,
        CallState.AWAITING_HUMAN,
        CallState.HANDED_OVER,
    ],
)
def test_marking_verified_outside_collection_is_refused(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.mark_verified(Caller())

    assert session.state is state


@pytest.mark.parametrize("state", [CallState.CONSENT, CallState.T0_OPEN])
def test_a_refused_verification_does_not_raise_the_caller_to_tier_one(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.mark_verified(Caller())

    assert session.tier is Tier.T0


@pytest.mark.parametrize(
    "state",
    [CallState.CONSENT, CallState.T0_OPEN, CallState.T1_VERIFIED, CallState.AWAITING_HUMAN],
)
def test_failing_verification_outside_collection_is_refused(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.mark_verification_failed()

    assert session.state is state
    assert session.escalation_reason is None


@pytest.mark.parametrize("state", [CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED])
def test_asking_for_a_person_while_already_waiting_for_one_is_refused(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.mark_awaiting_human()

    assert session.state is state
    assert session.escalation_reason is None


def test_a_second_takeover_while_one_is_running_is_refused():
    session = session_in(CallState.AWAITING_HUMAN)
    session.hand_over_to_supervisor()

    with pytest.raises(IllegalTransition):
        session.hand_over_to_supervisor()

    assert session.state is CallState.HANDED_OVER


def test_a_refused_second_takeover_still_lets_the_first_one_be_undone():
    session = session_in(CallState.AWAITING_HUMAN)
    session.hand_over_to_supervisor()
    with pytest.raises(IllegalTransition):
        session.hand_over_to_supervisor()

    session.return_to_hold()

    assert session.state is CallState.AWAITING_HUMAN


@pytest.mark.parametrize(
    "state",
    [CallState.CONSENT, CallState.T0_OPEN, CallState.T1_VERIFIED, CallState.AWAITING_HUMAN],
)
def test_returning_to_hold_without_a_takeover_is_refused(state):
    session = session_in(state)

    with pytest.raises(IllegalTransition):
        session.return_to_hold()

    assert session.state is state
