from enum import StrEnum


class CallState(StrEnum):
    CONSENT = "consent"
    T0_OPEN = "t0_open"
    COLLECTING_VERIFICATION = "collecting_verification"
    T1_VERIFIED = "t1_verified"
    AWAITING_PASSCODE = "awaiting_passcode"
    T2_VERIFIED = "t2_verified"
    CONFIRMING_CARD_BLOCK = "confirming_card_block"
    VERIFICATION_FAILED = "verification_failed"
    AWAITING_HUMAN = "awaiting_human"
    HANDED_OVER = "handed_over"
    WRAPPING_UP = "wrapping_up"
    RIGHT_PARTY_CHECK = "right_party_check"
    CONFIRMING_PROMISE = "confirming_promise"


STATES_EXPECTING_CALLER_SPEECH = frozenset(
    {
        CallState.CONSENT,
        CallState.T0_OPEN,
        CallState.COLLECTING_VERIFICATION,
        CallState.T1_VERIFIED,
        CallState.T2_VERIFIED,
        CallState.CONFIRMING_CARD_BLOCK,
        CallState.RIGHT_PARTY_CHECK,
        CallState.CONFIRMING_PROMISE,
    }
)

STATES_WAITING_FOR_A_PERSON = frozenset({CallState.AWAITING_HUMAN, CallState.VERIFICATION_FAILED})
