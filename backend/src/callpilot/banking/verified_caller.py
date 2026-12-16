from typing import Protocol

VERIFIED_TIER = "T1"


class VerifiedCallerRef(Protocol):
    """What banking needs from the verification module to serve account data."""

    @property
    def customer_id(self) -> str: ...

    @property
    def tier(self) -> str: ...


def require_verified(caller: VerifiedCallerRef) -> str:
    if getattr(caller, "tier", None) != VERIFIED_TIER:
        raise PermissionError("Account data is only available to a verified caller")
    return caller.customer_id
