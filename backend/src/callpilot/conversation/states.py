from enum import StrEnum


class CallState(StrEnum):
    CONSENT = "consent"
    T0_OPEN = "t0_open"
    COLLECTING_VERIFICATION = "collecting_verification"
    T1_VERIFIED = "t1_verified"
    VERIFICATION_FAILED = "verification_failed"
    AWAITING_HUMAN = "awaiting_human"
    HANDED_OVER = "handed_over"
