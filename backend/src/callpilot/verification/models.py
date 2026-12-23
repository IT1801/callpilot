from datetime import datetime
from enum import StrEnum

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class PasscodeStatus(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    WRONG = "wrong"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class PasscodeRecord(SQLModel, table=True):
    """One passcode sent on a call. It keeps only a MAC of the code, never the code."""

    __table_args__ = (UniqueConstraint("call_id", "send_number"),)

    id: int | None = Field(default=None, primary_key=True)
    call_id: str = Field(index=True)
    customer_id: str = Field(foreign_key="customer.id")
    send_number: int
    code_mac: str
    sent_at: datetime
    expires_at: datetime
    status: PasscodeStatus = PasscodeStatus.PENDING
