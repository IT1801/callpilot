from enum import StrEnum


class CallState(StrEnum):
    CONSENT = "consent"
    T0_OPEN = "t0_open"
    COLLECTING_VERIFICATION = "collecting_verification"
    T1_VERIFIED = "t1_verified"
    VERIFICATION_FAILED = "verification_failed"
    AWAITING_HUMAN = "awaiting_human"
    HANDED_OVER = "handed_over"


STATES_EXPECTING_CALLER_SPEECH = frozenset(
    {
        CallState.CONSENT,
        CallState.T0_OPEN,
        CallState.COLLECTING_VERIFICATION,
        CallState.T1_VERIFIED,
    }
)

STATES_WAITING_FOR_A_PERSON = frozenset({CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED})
