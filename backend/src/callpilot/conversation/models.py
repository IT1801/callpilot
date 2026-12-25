from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlmodel import JSON, Column, Field, SQLModel

from callpilot.banking.models import CardBlockReason
from callpilot.verification.policy import Tier


class Speaker(StrEnum):
    CUSTOMER = "customer"
    AI = "ai"
    SUPERVISOR = "supervisor"


class CallStatus(StrEnum):
    LIVE = "LIVE"
    COMPLETED = "Completed"
    CONSENT_REFUSED = "Consent refused"
    ABANDONED = "Abandoned"


class CallDirection(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ConsentRecord(StrEnum):
    AGREED = "agreed"
    REFUSED = "refused"


class Call(SQLModel, table=True):
    id: str = Field(primary_key=True)
    customer_id: str = Field(foreign_key="customer.id", index=True)
    status: CallStatus = CallStatus.LIVE
    tier: Tier = Tier.T0
    started_at: datetime
    ended_at: datetime | None = None
    consent: ConsentRecord | None = None
    card_block_intent: CardBlockReason | None = None
    direction: CallDirection = CallDirection.INBOUND
    campaign_id: str | None = Field(default=None, index=True)


class Turn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    call_id: str = Field(foreign_key="call.id", index=True)
    speaker: Speaker
    text: str
    offset_ms: int
    action: dict | None = Field(default=None, sa_column=Column(JSON))
    listening_ms: float | None = None
    deciding_ms: float | None = None
    speaking_ms: float | None = None
    network_ms: float | None = None
    total_ms: float | None = None


@dataclass(frozen=True)
class StepTimings:
    listening_ms: float
    deciding_ms: float | None
    speaking_ms: float
    network_ms: float
    total_ms: float
    turn_id: int | None = None


@dataclass(frozen=True)
class RecordedTurn:
    speaker: Speaker
    text: str
    offset_ms: int
    action: dict | None = None

    def as_client_message(self) -> dict:
        message = {
            "type": "transcript",
            "speaker": self.speaker.value,
            "text": self.text,
            "offset_ms": self.offset_ms,
        }
        if self.action is not None:
            message["action"] = self.action
        return message
