from typing import Protocol

from callpilot.conversation.models import CallDirection
from callpilot.conversation.states import CallState

TRANSITIONS: dict[CallState, frozenset[CallState]] = {
    CallState.CONSENT: frozenset(
        {CallState.T0_OPEN, CallState.RIGHT_PARTY_CHECK, CallState.AWAITING_HUMAN}
    ),
    CallState.RIGHT_PARTY_CHECK: frozenset(
        {CallState.COLLECTING_VERIFICATION, CallState.WRAPPING_UP, CallState.AWAITING_HUMAN}
    ),
    CallState.T0_OPEN: frozenset({CallState.COLLECTING_VERIFICATION, CallState.AWAITING_HUMAN}),
    CallState.COLLECTING_VERIFICATION: frozenset(
        {
            CallState.T1_VERIFIED,
            CallState.AWAITING_PASSCODE,
            CallState.VERIFICATION_FAILED,
            CallState.AWAITING_HUMAN,
            CallState.WRAPPING_UP,
        }
    ),
    CallState.T1_VERIFIED: frozenset({CallState.AWAITING_PASSCODE, CallState.AWAITING_HUMAN}),
    CallState.AWAITING_PASSCODE: frozenset(
        {
            CallState.T2_VERIFIED,
            CallState.VERIFICATION_FAILED,
            CallState.AWAITING_HUMAN,
            CallState.WRAPPING_UP,
        }
    ),
    CallState.T2_VERIFIED: frozenset(
        {
            CallState.CONFIRMING_CARD_BLOCK,
            CallState.CONFIRMING_PROMISE,
            CallState.AWAITING_HUMAN,
            CallState.WRAPPING_UP,
        }
    ),
    CallState.CONFIRMING_PROMISE: frozenset(
        {CallState.T2_VERIFIED, CallState.WRAPPING_UP, CallState.AWAITING_HUMAN}
    ),
    CallState.CONFIRMING_CARD_BLOCK: frozenset({CallState.T2_VERIFIED, CallState.AWAITING_HUMAN}),
    CallState.VERIFICATION_FAILED: frozenset({CallState.HANDED_OVER}),
    CallState.AWAITING_HUMAN: frozenset({CallState.HANDED_OVER}),
    CallState.HANDED_OVER: frozenset({CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED}),
    CallState.WRAPPING_UP: frozenset(),
}


REFUSED_BY_DIRECTION: dict[CallDirection, frozenset[CallState]] = {
    CallDirection.OUTBOUND: frozenset({CallState.T0_OPEN, CallState.T1_VERIFIED}),
    CallDirection.INBOUND: frozenset(
        {CallState.RIGHT_PARTY_CHECK, CallState.CONFIRMING_PROMISE, CallState.WRAPPING_UP}
    ),
}


class IllegalTransition(Exception):
    def __init__(self, source: CallState, target: CallState):
        super().__init__(f"A call cannot move from {source} to {target}.")
        self.source = source
        self.target = target


class HasCallState(Protocol):
    state: CallState


def move(session: HasCallState, to: CallState) -> None:
    refused_here = REFUSED_BY_DIRECTION.get(getattr(session, "direction", None), frozenset())
    is_refused_here = to in refused_here
    if is_refused_here or to not in TRANSITIONS.get(session.state, frozenset()):
        raise IllegalTransition(session.state, to)
    session.state = to
