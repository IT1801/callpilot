from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_serializer
from pydantic.alias_generators import to_camel

from callpilot.banking.models import CardBlockReason, CardType
from callpilot.collections.models import CampaignStatus
from callpilot.conversation.models import CallDirection, CallStatus, ConsentRecord, Speaker, Tier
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
    direction: CallDirection | None = None
    campaign_name: str | None = None

    @model_serializer(mode="wrap")
    def _leave_out_outbound_fields_on_inbound_calls(self, handler):
        data = handler(self)
        if self.direction is not CallDirection.OUTBOUND:
            data.pop("direction", None)
            data.pop("campaignName", None)
            data.pop("campaign_name", None)
        return data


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


class OutboundHandoverOut(ApiModel):
    campaign_name: str
    overdue_amount_label: str
    promise_status_label: str
    is_verified_for_loan: bool
    not_verified_warning: str | None = None


class HandoverSummaryOut(ApiModel):
    ai_summary: str
    verification_timeline: list[VerificationTimelineEntryOut]
    agent_actions: list[str]
    last_turns: list[HandoverTurnOut]
    suggested_next_step: str
    card_block: CardBlockOut | None
    outbound: OutboundHandoverOut | None = None

    @model_serializer(mode="wrap")
    def _leave_out_outbound_on_inbound_calls(self, handler):
        data = handler(self)
        if data.get("outbound") is None:
            data.pop("outbound", None)
        return data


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


class CampaignOut(ApiModel):
    id: str
    name: str
    created_at_ist: str
    status: CampaignStatus
    borrower_count: int


class UploadErrorOut(ApiModel):
    row: int | None
    message: str


class UploadPreviewOut(ApiModel):
    file_name: str
    row_count: int
    errors: list[UploadErrorOut]


class CampaignRefusalOut(ApiModel):
    errors: list[UploadErrorOut]
    name_error: str | None = None


class OutcomeCountsOut(ApiModel):
    connected: int = 0
    no_answer: int = 0
    failed: int = 0
    opted_out: int = 0
    promise_to_pay: int = 0


class PromiseOut(ApiModel):
    amount_rupees: int
    promised_for: date
    is_partial: bool


class BorrowerRowOut(ApiModel):
    row: int
    name: str
    loan_id: str
    overdue_amount_paise: int
    attempts_last_7_days: int
    is_being_called: bool
    last_outcome: str | None
    last_detail: str | None
    last_call_id: str | None
    promise: PromiseOut | None
    next_eligible_ist: str | None
    skip_reason: str | None


class ClockOut(ApiModel):
    is_shifted: bool
    now_ist: str


class CampaignDetailOut(ApiModel):
    campaign: CampaignOut
    attempted: int
    total: int
    calls_made: int
    outcome_counts: OutcomeCountsOut
    borrowers: list[BorrowerRowOut]


class RunRefusalCode(StrEnum):
    RUN_IN_PROGRESS = "run_in_progress"
    CAMPAIGN_FINISHED = "campaign_finished"
    NOT_RUNNING = "not_running"


class RunRefusal(ApiModel):
    code: RunRefusalCode
    message: str
