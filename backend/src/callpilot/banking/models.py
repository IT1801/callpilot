from datetime import date, datetime
from enum import StrEnum

from sqlmodel import Field, SQLModel


class Customer(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    phone: str
    date_of_birth: date


class Account(SQLModel, table=True):
    id: str = Field(primary_key=True)
    customer_id: str = Field(foreign_key="customer.id", unique=True)
    account_number: str
    balance_paise: int = 0


class TransactionDirection(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


class Transaction(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    account_id: str = Field(foreign_key="account.id", index=True)
    posted_on: date
    description: str
    amount_paise: int
    direction: TransactionDirection


class Loan(SQLModel, table=True):
    id: str = Field(primary_key=True)
    account_id: str = Field(foreign_key="account.id", index=True)
    is_active: bool = True
    emi_amount_paise: int
    next_due_date: date


class CardType(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


class CardStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"


class CardBlockReason(StrEnum):
    LOST = "lost"
    STOLEN = "stolen"
    SUSPECTED_FRAUD = "suspected_fraud"


class CardBlock(SQLModel, table=True):
    reference: str = Field(primary_key=True)
    call_id: str = Field(index=True)
    customer_id: str = Field(foreign_key="customer.id", index=True)
    reason: CardBlockReason
    blocked_at: datetime


class Card(SQLModel, table=True):
    id: str = Field(primary_key=True)
    account_id: str = Field(foreign_key="account.id", index=True)
    type: CardType
    last_four: str
    status: CardStatus = CardStatus.ACTIVE
    blocked_at: datetime | None = None
    block_reference: str | None = Field(default=None, foreign_key="cardblock.reference")
