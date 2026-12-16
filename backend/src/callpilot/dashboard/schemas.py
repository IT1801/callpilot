from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from callpilot.conversation.models import CallStatus, ConsentRecord, Speaker, Tier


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


class TicketRequest(ApiModel):
    customer_id: str


class TicketOut(ApiModel):
    ticket: str
