"""Vikram Sethi is the sixth demo customer: he verifies with his own details and has a loan but no cards."""

from datetime import date

from sqlmodel import Session, select

from callpilot.banking.loans import loan_directory
from callpilot.banking.models import Account, Card
from callpilot.verification.check import Claim, check
from callpilot.verification.policy import Tier

VIKRAM = "cust-vikram"


def verify(engine, date_of_birth: date, last_four: str):
    with Session(engine) as db:
        return check(db, VIKRAM, Claim(date_of_birth, last_four))


def test_his_date_of_birth_and_last_four_digits_pass_the_identity_check(seeded_engine):
    result = verify(seeded_engine, date(1983, 2, 27), "3176")

    assert result.passed is True
    assert (result.caller.customer_id, result.caller.tier) == (VIKRAM, Tier.T1)


def test_another_customers_details_do_not_pass_as_his(seeded_engine):
    assert verify(seeded_engine, date(1988, 4, 12), "4821").passed is False


def test_his_date_of_birth_with_the_wrong_digits_does_not_pass(seeded_engine):
    assert verify(seeded_engine, date(1983, 2, 27), "4821").passed is False


def test_he_has_one_active_loan_that_a_borrower_file_can_name(seeded_engine):
    with Session(seeded_engine) as db:
        loans = loan_directory(db)

    assert loans[VIKRAM] == {"loan-cust-vikram": True}


def test_he_has_no_cards(seeded_engine):
    with Session(seeded_engine) as db:
        account = db.exec(select(Account).where(Account.customer_id == VIKRAM)).one()
        assert db.exec(select(Card).where(Card.account_id == account.id)).all() == []
