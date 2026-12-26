"""The nine made-up Nova Bank customers: their details never collide, and the newest three are as agreed."""

from datetime import date

import pytest
from sqlmodel import Session, select

from callpilot.banking.loans import loan_directory
from callpilot.banking.models import Account, Customer, Loan
from callpilot.banking.seed import CARDS, DATES_OF_BIRTH, NOVA_BANK_CUSTOMERS
from callpilot.verification.check import Claim, check
from tests.card_support import card_rows

NEWER = {
    "cust-neha": ("Neha Joshi", date(1990, 6, 14), "2648", 11_800_00, 64_200_00),
    "cust-arjun": ("Arjun Rao", date(1986, 11, 3), "8035", 29_750_00, 19_855_00),
    "cust-sana": ("Sana Qureshi", date(1995, 1, 21), "1593", 7_605_00, 83_150_25),
}


def test_there_are_nine_customers_each_with_a_date_of_birth(seeded_engine):
    with Session(seeded_engine) as db:
        customers = db.exec(select(Customer)).all()

    assert len(customers) == len(NOVA_BANK_CUSTOMERS) == len(DATES_OF_BIRTH) == 9


def test_no_two_customers_share_the_last_four_digits_of_an_account(seeded_engine):
    last_fours = [number[-4:] for _id, _name, _phone, number in NOVA_BANK_CUSTOMERS]

    assert len(set(last_fours)) == len(last_fours)


def test_no_two_customers_share_an_account_number_or_a_phone_number(seeded_engine):
    with Session(seeded_engine) as db:
        numbers = [a.account_number for a in db.exec(select(Account))]
        phones = [c.phone for c in db.exec(select(Customer))]

    assert len(set(numbers)) == len(numbers) == 9
    assert len(set(phones)) == len(phones) == 9


def test_no_two_cards_share_their_last_four_and_none_matches_an_account_last_four(seeded_engine):
    card_digits = [last_four for _customer, _type, last_four, _status in CARDS]
    account_digits = {number[-4:] for _id, _name, _phone, number in NOVA_BANK_CUSTOMERS}

    assert len(set(card_digits)) == len(card_digits)
    assert not set(card_digits) & account_digits
    assert len({card.last_four for card in card_rows(seeded_engine).values()}) == len(card_digits)


@pytest.mark.parametrize("customer_id", list(NEWER))
def test_a_newer_customer_has_the_agreed_name_birth_date_and_account_digits(
    seeded_engine, customer_id
):
    name, date_of_birth, last_four, _emi, _balance = NEWER[customer_id]

    with Session(seeded_engine) as db:
        customer = db.get(Customer, customer_id)
        account = db.exec(select(Account).where(Account.customer_id == customer_id)).one()

    assert (customer.name, customer.date_of_birth) == (name, date_of_birth)
    assert account.account_number.endswith(last_four)


@pytest.mark.parametrize("customer_id", list(NEWER))
def test_a_newer_customer_has_the_agreed_balance_and_an_active_loan_with_the_agreed_emi(
    seeded_engine, customer_id
):
    *_, emi_paise, balance_paise = NEWER[customer_id]

    with Session(seeded_engine) as db:
        account = db.exec(select(Account).where(Account.customer_id == customer_id)).one()
        loan = db.exec(select(Loan).where(Loan.account_id == account.id)).one()
        directory = loan_directory(db)

    assert account.balance_paise == balance_paise
    assert (loan.is_active, loan.emi_amount_paise) == (True, emi_paise)
    assert directory[customer_id] == {f"loan-{customer_id}": True}


@pytest.mark.parametrize("customer_id", list(NEWER))
def test_a_newer_customer_has_no_cards(seeded_engine, customer_id):
    with Session(seeded_engine) as db:
        account = db.exec(select(Account).where(Account.customer_id == customer_id)).one()

    assert [c for c in card_rows(seeded_engine).values() if c.account_id == account.id] == []


@pytest.mark.parametrize("customer_id", list(NEWER))
def test_a_newer_customer_passes_the_identity_check_with_their_own_details_only(
    seeded_engine, customer_id
):
    _name, date_of_birth, last_four, *_ = NEWER[customer_id]

    with Session(seeded_engine) as db:
        own = check(db, customer_id, Claim(date_of_birth, last_four))
        others_digits = check(db, customer_id, Claim(date_of_birth, "4821"))
        others_birth = check(db, customer_id, Claim(date(1988, 4, 12), last_four))

    assert own.passed is True
    assert (others_digits.passed, others_birth.passed) == (False, False)
