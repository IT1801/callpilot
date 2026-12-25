from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel

from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail

DEFAULT_TIMEZONE = "Asia/Kolkata"


class CampaignStatus(StrEnum):
    READY = "ready"
    RUNNING = "running"
    STOPPED = "stopped"
    FINISHED = "finished"


class FinalState(StrEnum):
    PROMISE_TO_PAY = "promise_to_pay"
    OPTED_OUT = "opted_out"
    WRONG_NUMBER = "wrong_number"


class HoldReason(StrEnum):
    DISPUTE = "dispute"
    STOP_CALLING = "stop_calling"


class Campaign(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    file_name: str
    created_at: datetime
    status: CampaignStatus = CampaignStatus.READY
    borrower_count: int


class CampaignBorrower(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("campaign_id", "loan_id"),)

    id: int | None = Field(default=None, primary_key=True)
    campaign_id: str = Field(foreign_key="campaign.id", index=True)
    row: int
    customer_id: str = Field(foreign_key="customer.id")
    loan_id: str = Field(foreign_key="loan.id")
    overdue_paise: int
    overdue_since: date
    timezone: str = DEFAULT_TIMEZONE
    final_state: FinalState | None = None
    last_skip_reason: str | None = None


class CallAttempt(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    campaign_id: str = Field(foreign_key="campaign.id", index=True)
    campaign_borrower_id: int = Field(foreign_key="campaignborrower.id")
    customer_id: str = Field(foreign_key="customer.id", index=True)
    call_id: str | None = Field(default=None, foreign_key="call.id")
    dialled_at: datetime = Field(index=True)
    outcome: AttemptOutcome | None = None
    detail: OutcomeDetail | None = None
    settled_at: datetime | None = None


class PromiseToPay(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    call_id: str = Field(foreign_key="call.id", unique=True)
    campaign_id: str = Field(foreign_key="campaign.id")
    campaign_borrower_id: int = Field(foreign_key="campaignborrower.id")
    loan_id: str = Field(foreign_key="loan.id")
    amount_rupees: int
    promised_for: date
    is_partial: bool
    recorded_at: datetime


class ContactHold(SQLModel, table=True):
    customer_id: str = Field(primary_key=True, foreign_key="customer.id")
    reason: HoldReason
    call_id: str = Field(foreign_key="call.id")
    campaign_id: str = Field(foreign_key="campaign.id")
    created_at: datetime
