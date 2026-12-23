import hmac
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from sqlmodel import Session

from callpilot.banking import accounts
from callpilot.verification.passcode import PasscodeOutcome
from callpilot.verification.policy import Tier

LAST_FOUR_LENGTH = 4


class VerificationItem(StrEnum):
    DATE_OF_BIRTH = "date_of_birth"
    ACCOUNT_LAST_FOUR = "account_last_four"


CHECKED_ITEMS = (VerificationItem.DATE_OF_BIRTH, VerificationItem.ACCOUNT_LAST_FOUR)

_ISSUER = object()


@dataclass(frozen=True)
class VerifiedCaller:
    """Proof that a caller passed verification. Only `check` hands one out."""

    customer_id: str
    tier: Tier
    _issued_by: object = field(repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self._issued_by is not _ISSUER:
            raise PermissionError("A VerifiedCaller can only be issued by verification.check")


@dataclass(frozen=True)
class Claim:
    date_of_birth: date
    account_last_four: str


@dataclass(frozen=True)
class VerificationResult:
    items_checked: tuple[VerificationItem, ...]
    caller: VerifiedCaller | None

    @property
    def passed(self) -> bool:
        return self.caller is not None


def check(db: Session, customer_id: str, claim: Claim) -> VerificationResult:
    customer = accounts.find_customer(db, customer_id)
    account = accounts.find_account_for_customer(db, customer_id)
    if customer is None or account is None:
        return VerificationResult(CHECKED_ITEMS, caller=None)
    date_matches = customer.date_of_birth == claim.date_of_birth
    digits_match = _same_text(account.account_number[-LAST_FOUR_LENGTH:], claim.account_last_four)
    if date_matches and digits_match:
        return VerificationResult(CHECKED_ITEMS, caller=_issue_caller(customer_id))
    return VerificationResult(CHECKED_ITEMS, caller=None)


def step_up(caller: object, outcome: PasscodeOutcome) -> VerifiedCaller | None:
    """A T2 caller, only for an issued T1 caller whose passcode passed."""
    is_issued_t1 = isinstance(caller, VerifiedCaller) and caller.tier is Tier.T1
    if outcome is not PasscodeOutcome.PASSED or not is_issued_t1:
        return None
    return _issue_caller(caller.customer_id, Tier.T2)


def _issue_caller(customer_id: str, tier: Tier = Tier.T1) -> VerifiedCaller:
    return VerifiedCaller(customer_id=customer_id, tier=tier, _issued_by=_ISSUER)


def _same_text(expected: str, given: str) -> bool:
    return hmac.compare_digest(expected.encode(), given.encode())
