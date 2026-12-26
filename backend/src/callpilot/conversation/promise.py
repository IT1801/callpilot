from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class OverdueFacts:
    overdue_paise: int
    overdue_since: date


@dataclass(frozen=True)
class PromiseOk:
    is_partial: bool


@dataclass(frozen=True)
class DateOutOfWindow:
    latest: date


@dataclass(frozen=True)
class AmountTooHigh:
    overdue_rupees: int


@dataclass(frozen=True)
class DateAndAmountOutOfRange:
    latest: date
    overdue_rupees: int


@dataclass(frozen=True)
class AmountInvalid:
    pass


PromiseCheck = PromiseOk | DateOutOfWindow | AmountTooHigh | DateAndAmountOutOfRange | AmountInvalid


@dataclass(frozen=True)
class PromiseDraft:
    amount_rupees: int
    promised_for: date
    is_partial: bool


@dataclass
class PromiseRequest:
    """What the borrower was told is overdue, and where the promise to pay has got to."""

    facts: OverdueFacts
    today: date
    draft: PromiseDraft | None = None
    unclear_confirmations: int = 0
    reasks_used: int = 0
    readback_refusals: int = 0
    recorded: bool = False
