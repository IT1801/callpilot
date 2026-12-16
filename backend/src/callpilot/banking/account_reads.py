from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from callpilot.banking.models import Account, Loan, Transaction
from callpilot.banking.verified_caller import VerifiedCallerRef, require_verified


@dataclass(frozen=True)
class NextEmi:
    due_date: date
    amount_paise: int


def get_available_balance_paise(db: Session, caller: VerifiedCallerRef) -> int:
    return _account_of(db, caller).balance_paise


def get_recent_transactions(
    db: Session, caller: VerifiedCallerRef, limit: int
) -> list[Transaction]:
    statement = (
        select(Transaction)
        .where(Transaction.account_id == _account_of(db, caller).id)
        .order_by(Transaction.posted_on.desc(), Transaction.id.desc())
        .limit(limit)
    )
    return list(db.exec(statement))


def get_next_emi(db: Session, caller: VerifiedCallerRef) -> NextEmi | None:
    statement = (
        select(Loan)
        .where(Loan.account_id == _account_of(db, caller).id, Loan.is_active)
        .order_by(Loan.next_due_date)
    )
    loan = db.exec(statement).first()
    if loan is None:
        return None
    return NextEmi(due_date=loan.next_due_date, amount_paise=loan.emi_amount_paise)


def _account_of(db: Session, caller: VerifiedCallerRef) -> Account:
    statement = select(Account).where(Account.customer_id == require_verified(caller))
    return db.exec(statement).one()
