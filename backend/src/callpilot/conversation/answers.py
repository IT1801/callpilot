from datetime import date

from callpilot.banking.account_reads import NextEmi
from callpilot.banking.models import Transaction

FIRST_TRANSACTIONS_SHOWN = 3
EXTRA_TRANSACTIONS_OFFERED = 2
TRANSACTIONS_FETCHED = FIRST_TRANSACTIONS_SHOWN + EXTRA_TRANSACTIONS_OFFERED
INDIAN_GROUP_SIZE = 2
FIRST_GROUP_SIZE = 3
PAISE_PER_RUPEE = 100


def format_rupees(paise: int) -> str:
    rupees, remainder = divmod(abs(paise), PAISE_PER_RUPEE)
    sign = "-" if paise < 0 else ""
    return f"{sign}₹{_group_indian_digits(str(rupees))}.{remainder:02d}"


def format_date(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def balance_answer(balance_paise: int) -> dict:
    return {"available_balance": format_rupees(balance_paise)}


def transactions_answer(fetched: list[Transaction], is_asking_for_more: bool) -> dict:
    first, extra = fetched[:FIRST_TRANSACTIONS_SHOWN], fetched[FIRST_TRANSACTIONS_SHOWN:]
    shown, further = (extra, []) if is_asking_for_more else (first, extra)
    answer = {
        "transactions": [_describe_transaction(transaction) for transaction in shown],
        "more_available": len(further),
    }
    if not shown:
        answer["note"] = "There are no transactions to read."
    return answer


def emi_answer(emi: NextEmi | None) -> dict:
    if emi is None:
        return {"note": "The customer has no active loan, so no EMI is due."}
    return {
        "next_emi_due_date": format_date(emi.due_date),
        "amount": format_rupees(emi.amount_paise),
    }


def _describe_transaction(transaction: Transaction) -> dict:
    return {
        "date": format_date(transaction.posted_on),
        "description": transaction.description,
        "amount": format_rupees(transaction.amount_paise),
        "type": transaction.direction.value,
    }


def _group_indian_digits(digits: str) -> str:
    head, last_group = digits[:-FIRST_GROUP_SIZE], digits[-FIRST_GROUP_SIZE:]
    groups = []
    while head:
        groups.insert(0, head[-INDIAN_GROUP_SIZE:])
        head = head[:-INDIAN_GROUP_SIZE]
    return ",".join([*groups, last_group])
