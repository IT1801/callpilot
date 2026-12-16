from sqlmodel import Session, select

from callpilot.banking.models import Account, Customer


def list_customers(session: Session) -> list[Customer]:
    return list(session.exec(select(Customer).order_by(Customer.name)))


def find_customer(session: Session, customer_id: str) -> Customer | None:
    return session.get(Customer, customer_id)


def find_account_for_customer(session: Session, customer_id: str) -> Account | None:
    return session.exec(select(Account).where(Account.customer_id == customer_id)).first()
