from sqlmodel import Field, SQLModel


class Customer(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    phone: str


class Account(SQLModel, table=True):
    id: str = Field(primary_key=True)
    customer_id: str = Field(foreign_key="customer.id", unique=True)
    account_number: str
