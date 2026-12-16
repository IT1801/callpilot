from datetime import date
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
