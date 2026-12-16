from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel


class Speaker(StrEnum):
    CUSTOMER = "customer"
    AI = "ai"
    SUPERVISOR = "supervisor"


class CallStatus(StrEnum):
    LIVE = "LIVE"
    COMPLETED = "Completed"
    CONSENT_REFUSED = "Consent refused"
    ABANDONED = "Abandoned"


class Tier(StrEnum):
    T0 = "T0"
    T1 = "T1"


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


class Turn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    call_id: str = Field(foreign_key="call.id", index=True)
    speaker: Speaker
    text: str
    offset_ms: int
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

    def as_client_message(self) -> dict:
        return {
            "type": "transcript",
            "speaker": self.speaker.value,
            "text": self.text,
            "offset_ms": self.offset_ms,
        }
