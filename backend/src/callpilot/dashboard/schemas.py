from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from callpilot.banking.models import CardBlockReason, CardType
from callpilot.conversation.models import CallStatus, ConsentRecord, Speaker, Tier
from callpilot.escalation.models import EscalationReason, EscalationStatus


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class StepTimingsOut(ApiModel):
    listening_ms: float
    deciding_ms: float | None
    speaking_ms: float
    network_ms: float
    total_ms: float


class TurnOut(ApiModel):
    speaker: Speaker
    text: str
    offset_ms: int
    timings: StepTimingsOut | None
    action: dict | None = None


class CallSummary(ApiModel):
    id: str
    customer_name: str
    masked_account: str
    started_at: datetime
    ended_at: datetime | None
    status: CallStatus
    tier: Tier
    consent: ConsentRecord | None


class CallDetail(CallSummary):
    turns: list[TurnOut]


class DemoCustomer(ApiModel):
    id: str
    name: str
    masked_phone: str


class DemoConfig(ApiModel):
    fake_providers: bool
    dev_outbox: bool


class OutboxMessageOut(ApiModel):
    id: int
    to_masked_phone: str
    body: str
    sent_at: datetime


class TicketRequest(ApiModel):
    customer_id: str


class TicketOut(ApiModel):
    ticket: str


class EscalationCard(ApiModel):
    id: str
    call_id: str
    customer_name: str
    masked_account: str
    tier: Tier
    reason: EscalationReason
    reason_text: str
    status: EscalationStatus
    waiting_since: datetime
    wait_seconds: int
    wait_stopped_at: datetime | None
    taken_over_by: str | None
    taken_over_by_id: int | None
    is_urgent: bool
    card_block_intent: CardBlockReason | None


class VerificationTimelineEntryOut(ApiModel):
    check: str
    result: str
    at_ist: str


class HandoverTurnOut(ApiModel):
    speaker: Speaker
    text: str


class CardBlockOut(ApiModel):
    intent: CardBlockReason
    status_label: str


class HandoverSummaryOut(ApiModel):
    ai_summary: str
    verification_timeline: list[VerificationTimelineEntryOut]
    agent_actions: list[str]
    last_turns: list[HandoverTurnOut]
    suggested_next_step: str
    card_block: CardBlockOut | None


class EscalationDetail(EscalationCard):
    handover_summary: HandoverSummaryOut


class TakeoverRefusalCode(StrEnum):
    ALREADY_TAKEN_OVER = "already_taken_over"
    SUPERVISOR_IN_TAKEOVER = "supervisor_in_takeover"
    CALLER_LEFT = "caller_left"
    ALREADY_RESOLVED = "already_resolved"
    NOT_YOUR_TAKEOVER = "not_your_takeover"
    UNDO_WINDOW_CLOSED = "undo_window_closed"


class TakeoverRefusal(ApiModel):
    code: TakeoverRefusalCode
    message: str
    taken_over_by: str | None = None


class TakeoverStartedOut(ApiModel):
    escalation: EscalationDetail
    audio_ticket: str
    undo_seconds: int
    recording_reminder: bool


class EscalationOut(ApiModel):
    escalation: EscalationDetail


class CardBlockRow(ApiModel):
    call_id: str
    customer_name: str
    card_type: CardType
    last_four: str
    reason: CardBlockReason
    reference: str
    blocked_at_ist: str


class FailedStep(StrEnum):
    DATE_OF_BIRTH_AND_DIGITS = "Date of birth and digits"
    PASSCODE_WRONG = "Passcode wrong"
    PASSCODE_EXPIRED = "Passcode expired"


class CallType(StrEnum):
    CARD_BLOCK = "Card block"
    ACCOUNT_QUERY = "Account query"


class FailedAttemptRow(ApiModel):
    call_id: str
    customer_name: str
    call_type: CallType
    failed_step: FailedStep
    at_ist: str
