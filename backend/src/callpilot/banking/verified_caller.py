from typing import Protocol

VERIFIED_TIERS = frozenset({"T1", "T2"})
STEP_UP_TIER = "T2"


class VerifiedCallerRef(Protocol):
    """What banking needs from the verification module to serve account data."""

    @property
    def customer_id(self) -> str: ...

    @property
    def tier(self) -> str: ...


def require_verified(caller: VerifiedCallerRef) -> str:
    if getattr(caller, "tier", None) not in VERIFIED_TIERS:
        raise PermissionError("Account data is only available to a verified caller")
    return caller.customer_id


def require_step_up(caller: VerifiedCallerRef) -> str:
    if getattr(caller, "tier", None) != STEP_UP_TIER:
        raise PermissionError("This action needs a caller who passed the one-time passcode")
    return caller.customer_id
