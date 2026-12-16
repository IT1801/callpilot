from datetime import date

import pytest
from sqlmodel import Session

from callpilot.banking import account_reads
from callpilot.banking.models import TransactionDirection
from callpilot.banking.seed import DATES_OF_BIRTH, NOVA_BANK_CUSTOMERS
from callpilot.verification.check import Claim, VerifiedCaller, check

LAST_FOUR_BY_CUSTOMER = {cid: number[-4:] for cid, _n, _p, number in NOVA_BANK_CUSTOMERS}
EMI_ON_5_MARCH = account_reads.NextEmi(due_date=date(2026, 3, 5), amount_paise=1_845_000)


def verified(db: Session, customer_id: str) -> VerifiedCaller:
    claim = Claim(DATES_OF_BIRTH[customer_id], LAST_FOUR_BY_CUSTOMER[customer_id])
    result = check(db, customer_id, claim)
    assert result.caller is not None
    return result.caller


@pytest.fixture
def db(seeded_engine):
    with Session(seeded_engine) as session:
        yield session


def test_balance_is_the_verified_customers_own_balance_in_paise(db):
    assert account_reads.get_available_balance_paise(db, verified(db, "cust-aarav")) == 12_435_050
    assert account_reads.get_available_balance_paise(db, verified(db, "cust-diya")) == 4_820_000


def test_recent_transactions_are_newest_first(db):
    transactions = account_reads.get_recent_transactions(db, verified(db, "cust-aarav"), limit=3)

    assert [t.description for t in transactions] == [
        "Swiggy order",
        "Salary credit",
        "Electricity bill",
    ]


def test_recent_transactions_carry_date_amount_and_direction(db):
    [latest] = account_reads.get_recent_transactions(db, verified(db, "cust-aarav"), limit=1)

    assert (latest.posted_on, latest.amount_paise, latest.direction) == (
        date(2026, 2, 27),
        54_900,
        TransactionDirection.DEBIT,
    )


def test_recent_transactions_are_capped_at_the_limit_asked_for(db):
    five = account_reads.get_recent_transactions(db, verified(db, "cust-aarav"), limit=5)

    assert len(five) == 5


def test_a_customer_with_fewer_transactions_than_the_limit_gets_only_those_they_have(db):
    transactions = account_reads.get_recent_transactions(db, verified(db, "cust-diya"), limit=5)

    assert [t.description for t in transactions] == ["Grocery store", "Freelance payment"]


def test_a_customer_with_no_transactions_gets_an_empty_list(db):
    assert account_reads.get_recent_transactions(db, verified(db, "cust-rohan"), limit=5) == []


def test_transactions_of_other_customers_are_never_returned(db):
    diya = account_reads.get_recent_transactions(db, verified(db, "cust-diya"), limit=5)

    assert "Swiggy order" not in [t.description for t in diya]


def test_next_emi_is_the_active_loans_due_date_and_amount(db):
    assert account_reads.get_next_emi(db, verified(db, "cust-aarav")) == EMI_ON_5_MARCH


def test_a_customer_without_a_loan_has_no_next_emi(db):
    assert account_reads.get_next_emi(db, verified(db, "cust-rohan")) is None


def test_a_closed_loan_is_not_reported_as_a_next_emi(db):
    assert account_reads.get_next_emi(db, verified(db, "cust-ishita")) is None


@pytest.mark.parametrize(
    "read",
    [
        lambda db, caller: account_reads.get_available_balance_paise(db, caller),
        lambda db, caller: account_reads.get_recent_transactions(db, caller, 3),
        lambda db, caller: account_reads.get_next_emi(db, caller),
    ],
    ids=["balance", "transactions", "emi"],
)
def test_reads_refuse_to_serve_without_a_caller(db, read):
    with pytest.raises(PermissionError):
        read(db, None)


@pytest.mark.parametrize(
    "read",
    [
        lambda db, caller: account_reads.get_available_balance_paise(db, caller),
        lambda db, caller: account_reads.get_recent_transactions(db, caller, 3),
        lambda db, caller: account_reads.get_next_emi(db, caller),
    ],
    ids=["balance", "transactions", "emi"],
)
def test_reads_refuse_to_serve_a_customer_id_string_in_place_of_a_verified_caller(db, read):
    with pytest.raises(PermissionError):
        read(db, "cust-aarav")


def test_reads_refuse_a_lookalike_object_that_was_not_issued_by_verification(db):
    class Lookalike:
        customer_id = "cust-aarav"

    with pytest.raises(PermissionError):
        account_reads.get_available_balance_paise(db, Lookalike())


@pytest.mark.parametrize("tier", ["T0", "", None])
def test_reads_refuse_an_object_that_carries_a_customer_id_but_not_the_verified_tier(db, tier):
    class Claimant:
        customer_id = "cust-aarav"

    claimant = Claimant()
    claimant.tier = tier

    with pytest.raises(PermissionError):
        account_reads.get_recent_transactions(db, claimant, 3)
