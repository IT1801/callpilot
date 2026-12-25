from collections.abc import Mapping

from sqlmodel import Session, select

from callpilot.banking.models import Account, Customer, Loan

LoanDirectory = Mapping[str, Mapping[str, bool]]
"""customer id -> {loan id: is the loan active}, with an empty mapping for a customer with no loan"""


def loan_directory(db: Session) -> LoanDirectory:
    directory: dict[str, dict[str, bool]] = {
        customer_id: {} for customer_id in db.exec(select(Customer.id))
    }
    loans = select(Account.customer_id, Loan.id, Loan.is_active).join(
        Loan, Loan.account_id == Account.id
    )
    for customer_id, loan_id, is_active in db.exec(loans):
        directory[customer_id][loan_id] = is_active
    return directory
