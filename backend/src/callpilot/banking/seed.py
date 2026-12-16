from datetime import date

from sqlalchemy import Engine
from sqlmodel import Session, select

from callpilot.banking.models import (
    Account,
    Customer,
    Loan,
    Transaction,
    TransactionDirection,
)

DEBIT = TransactionDirection.DEBIT
CREDIT = TransactionDirection.CREDIT

NOVA_BANK_CUSTOMERS = [
    ("cust-aarav", "Aarav Mehta", "+91 98765 43210", "501200004821"),
    ("cust-diya", "Diya Kapoor", "+91 91234 55678", "501200007364"),
    ("cust-rohan", "Rohan Deshmukh", "+91 99887 10234", "501200002095"),
    ("cust-ishita", "Ishita Banerjee", "+91 90012 88451", "501200009918"),
    ("cust-karan", "Karan Malhotra", "+91 97001 66329", "501200005507"),
]

DATES_OF_BIRTH = {
    "cust-aarav": date(1988, 4, 12),
    "cust-diya": date(1991, 9, 23),
    "cust-rohan": date(1985, 1, 5),
    "cust-ishita": date(1994, 11, 30),
    "cust-karan": date(1979, 7, 18),
}

BALANCES_PAISE = {
    "cust-aarav": 12_435_050,
    "cust-diya": 4_820_000,
    "cust-rohan": 125_075,
    "cust-ishita": 9_876_543,
    "cust-karan": 3_150_025,
}

# (customer, posted on, description, amount in paise, direction). Aarav has six, so the
# five-transaction cap is visible; Diya has two and Rohan none.
TRANSACTIONS = [
    ("cust-aarav", date(2026, 2, 27), "Swiggy order", 54_900, DEBIT),
    ("cust-aarav", date(2026, 2, 25), "Salary credit", 8_500_000, CREDIT),
    ("cust-aarav", date(2026, 2, 22), "Electricity bill", 184_050, DEBIT),
    ("cust-aarav", date(2026, 2, 18), "ATM withdrawal", 500_000, DEBIT),
    ("cust-aarav", date(2026, 2, 12), "UPI from Neha Mehta", 250_000, CREDIT),
    ("cust-aarav", date(2026, 2, 3), "Amazon purchase", 129_900, DEBIT),
    ("cust-diya", date(2026, 2, 26), "Grocery store", 312_575, DEBIT),
    ("cust-diya", date(2026, 2, 20), "Freelance payment", 1_800_000, CREDIT),
    ("cust-ishita", date(2026, 2, 28), "Rent payment", 2_200_000, DEBIT),
    ("cust-ishita", date(2026, 2, 24), "Salary credit", 6_400_000, CREDIT),
    ("cust-ishita", date(2026, 2, 21), "Mobile recharge", 59_900, DEBIT),
    ("cust-ishita", date(2026, 2, 15), "Interest credit", 41_233, CREDIT),
    ("cust-ishita", date(2026, 2, 9), "Movie tickets", 90_000, DEBIT),
    ("cust-karan", date(2026, 2, 27), "Fuel station", 350_000, DEBIT),
    ("cust-karan", date(2026, 2, 23), "Business receipt", 4_500_000, CREDIT),
    ("cust-karan", date(2026, 2, 16), "Insurance premium", 725_000, DEBIT),
    ("cust-karan", date(2026, 2, 8), "Restaurant", 148_050, DEBIT),
]

# (customer, is active, EMI in paise, next due date). Rohan has no loan, Ishita's is closed.
LOANS = [
    ("cust-aarav", True, 1_845_000, date(2026, 3, 5)),
    ("cust-diya", True, 925_050, date(2026, 3, 10)),
    ("cust-ishita", False, 640_000, date(2025, 12, 5)),
    ("cust-karan", True, 2_250_000, date(2026, 3, 15)),
]


def seed_customers(engine: Engine) -> None:
    with Session(engine) as session:
        if session.exec(select(Customer)).first() is not None:
            return
        _add_customers(session)
        _add_accounts(session)
        session.flush()
        _add_transactions(session)
        _add_loans(session)
        session.commit()


def _add_customers(session: Session) -> None:
    for customer_id, name, phone, _ in NOVA_BANK_CUSTOMERS:
        session.add(
            Customer(
                id=customer_id, name=name, phone=phone, date_of_birth=DATES_OF_BIRTH[customer_id]
            )
        )
    session.flush()


def _add_accounts(session: Session) -> None:
    for customer_id, _, _, account_number in NOVA_BANK_CUSTOMERS:
        session.add(
            Account(
                id=_account_id(customer_id),
                customer_id=customer_id,
                account_number=account_number,
                balance_paise=BALANCES_PAISE[customer_id],
            )
        )


def _add_transactions(session: Session) -> None:
    for customer_id, posted_on, description, amount_paise, direction in TRANSACTIONS:
        session.add(
            Transaction(
                account_id=_account_id(customer_id),
                posted_on=posted_on,
                description=description,
                amount_paise=amount_paise,
                direction=direction,
            )
        )


def _add_loans(session: Session) -> None:
    for customer_id, is_active, emi_amount_paise, next_due_date in LOANS:
        session.add(
            Loan(
                id=f"loan-{customer_id}",
                account_id=_account_id(customer_id),
                is_active=is_active,
                emi_amount_paise=emi_amount_paise,
                next_due_date=next_due_date,
            )
        )


def _account_id(customer_id: str) -> str:
    return f"acct-{customer_id}"
