from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Protocol

from callpilot.banking.verified_caller import VerifiedCallerRef
from callpilot.clock import Clock
from callpilot.conversation.promise import OverdueFacts, PromiseCheck, PromiseDraft


class AttemptOutcome(StrEnum):
    CONNECTED = "connected"
    NO_ANSWER = "no_answer"
    FAILED = "failed"
    OPTED_OUT = "opted_out"
    PROMISE_TO_PAY = "promise_to_pay"


class ContactRequestKind(StrEnum):
    DISPUTE = "dispute"
    STOP_CALLING = "stop_calling"


class OutcomeDetail(StrEnum):
    NOT_AVAILABLE = "not_available"
    WRONG_NUMBER = "wrong_number"
    CONSENT_REFUSED = "consent_refused"
    VERIFICATION_FAILED = "verification_failed"
    NO_PROMISE = "no_promise"
    HANDED_TO_PERSON = "handed_to_person"
    BORROWER_HUNG_UP = "borrower_hung_up"


@dataclass(frozen=True)
class OutboundHandoverFacts:
    """For the supervisor's handover packet only: it never reaches the model."""

    campaign_name: str
    overdue_paise: int
    promise: PromiseDraft | None


class CampaignLink(Protocol):
    """What an outbound call needs from the campaign it belongs to (implemented by collections)."""

    @property
    def campaign_id(self) -> str: ...

    def call_opened(self, call_id: str) -> None: ...

    def overdue_facts(self, caller: VerifiedCallerRef) -> OverdueFacts:
        """Raises PermissionError below T2."""
        ...

    def check_promise(
        self, caller: VerifiedCallerRef, amount_rupees: int, promised_for: date
    ) -> PromiseCheck: ...

    def record_promise(self, caller: VerifiedCallerRef, draft: PromiseDraft) -> bool:
        """False when a promise was already recorded for this call."""
        ...

    def mark_wrong_number(self) -> None:
        """The borrower is not dialled again in this campaign, from now on."""
        ...

    def place_hold(self, kind: ContactRequestKind, tier: str) -> None:
        """A permanent do-not-call hold, written at once so a run in progress skips the borrower."""
        ...

    def note_outcome(self, outcome: AttemptOutcome, detail: OutcomeDetail | None) -> None: ...

    def handover_facts(self) -> OutboundHandoverFacts: ...

    def call_ended(self) -> None: ...


@dataclass(frozen=True)
class OutboundCall:
    """The only outbound data a session holds before the passcode: a first name and the link."""

    first_name: str
    link: CampaignLink


@dataclass(frozen=True)
class OutboundEnvironment:
    link: CampaignLink
    clock: Clock
