from sqlalchemy import Engine
from sqlmodel import Session, select

from callpilot.banking.models import Account, Customer

NOVA_BANK_CUSTOMERS = [
    ("cust-aarav", "Aarav Mehta", "+91 98765 43210", "501200004821"),
    ("cust-diya", "Diya Kapoor", "+91 91234 55678", "501200007364"),
    ("cust-rohan", "Rohan Deshmukh", "+91 99887 10234", "501200002095"),
    ("cust-ishita", "Ishita Banerjee", "+91 90012 88451", "501200009918"),
    ("cust-karan", "Karan Malhotra", "+91 97001 66329", "501200005507"),
]


def seed_customers(engine: Engine) -> None:
    with Session(engine) as session:
        if session.exec(select(Customer)).first() is not None:
            return
        for customer_id, name, phone, _ in NOVA_BANK_CUSTOMERS:
            session.add(Customer(id=customer_id, name=name, phone=phone))
        session.flush()
        for customer_id, _, _, account_number in NOVA_BANK_CUSTOMERS:
            session.add(
                Account(
                    id=f"acct-{customer_id}", customer_id=customer_id, account_number=account_number
                )
            )
        session.commit()
