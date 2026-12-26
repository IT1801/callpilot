from datetime import datetime
from enum import StrEnum

from sqlmodel import JSON, Column, Field, SQLModel

from callpilot.banking.models import CardBlockReason


class EscalationReason(StrEnum):
    HUMAN_REQUESTED = "human_requested"
    CONSENT_REFUSED = "consent_refused"
    VERIFICATION_FAILED = "verification_failed"
    UNRESOLVED = "unresolved"
    PASSCODE_EXPIRED = "passcode_expired"
    CARD_BLOCK_FAILED = "card_block_failed"
    FRAUD_REVIEW = "fraud_review"
    DISPUTE = "dispute"
    STOP_CALLING = "stop_calling"


class EscalationStatus(StrEnum):
    WAITING = "waiting"
    TAKEN_OVER = "taken_over"
    CALLBACK_NEEDED = "callback_needed"
    RESOLVED = "resolved"


class CallbackCause(StrEnum):
    NO_SUPERVISOR_FREE = "no_supervisor_free"
    TIMED_OUT = "timed_out"
    CALLER_LEFT = "caller_left"
    CALLBACK_REQUESTED = "callback_requested"


class TakeoverEnd(StrEnum):
    SUPERVISOR_ENDED = "supervisor_ended"
    CALLER_DISCONNECTED = "caller_disconnected"
    SUPERVISOR_LEFT = "supervisor_left"


class Escalation(SQLModel, table=True):
    id: str = Field(primary_key=True)
    call_id: str = Field(unique=True, index=True)
    customer_id: str = Field(foreign_key="customer.id", index=True)
    reason: EscalationReason
    status: EscalationStatus = Field(default=EscalationStatus.WAITING, index=True)
    tier: str
    waiting_since: datetime
    wait_stopped_at: datetime | None = None
    reason_text: str
    ai_summary: str
    suggested_next_step: str
    handover: dict = Field(default_factory=dict, sa_column=Column(JSON))
    is_urgent: bool = False
    card_block_intent: CardBlockReason | None = None
    taken_over_by_id: int | None = None
    taken_over_by_name: str | None = None
