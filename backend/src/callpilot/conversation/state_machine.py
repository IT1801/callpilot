from typing import Protocol

from callpilot.conversation.states import CallState

TRANSITIONS: dict[CallState, frozenset[CallState]] = {
    CallState.CONSENT: frozenset({CallState.T0_OPEN, CallState.AWAITING_HUMAN}),
    CallState.T0_OPEN: frozenset({CallState.COLLECTING_VERIFICATION, CallState.AWAITING_HUMAN}),
    CallState.COLLECTING_VERIFICATION: frozenset(
        {
            CallState.T1_VERIFIED,
            CallState.AWAITING_PASSCODE,
            CallState.VERIFICATION_FAILED,
            CallState.AWAITING_HUMAN,
        }
    ),
    CallState.T1_VERIFIED: frozenset({CallState.AWAITING_PASSCODE, CallState.AWAITING_HUMAN}),
    CallState.AWAITING_PASSCODE: frozenset(
        {CallState.T2_VERIFIED, CallState.VERIFICATION_FAILED, CallState.AWAITING_HUMAN}
    ),
    CallState.T2_VERIFIED: frozenset({CallState.CONFIRMING_CARD_BLOCK, CallState.AWAITING_HUMAN}),
    CallState.CONFIRMING_CARD_BLOCK: frozenset({CallState.T2_VERIFIED, CallState.AWAITING_HUMAN}),
    CallState.VERIFICATION_FAILED: frozenset({CallState.HANDED_OVER}),
    CallState.AWAITING_HUMAN: frozenset({CallState.HANDED_OVER}),
    CallState.HANDED_OVER: frozenset({CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED}),
}


class IllegalTransition(Exception):
    def __init__(self, source: CallState, target: CallState):
        super().__init__(f"A call cannot move from {source} to {target}.")
        self.source = source
        self.target = target


class HasCallState(Protocol):
    state: CallState


def move(session: HasCallState, to: CallState) -> None:
    if to not in TRANSITIONS.get(session.state, frozenset()):
        raise IllegalTransition(session.state, to)
    session.state = to
