from datetime import date

import pytest
from sqlmodel import Session

from callpilot.banking.seed import DATES_OF_BIRTH, NOVA_BANK_CUSTOMERS
from callpilot.verification.check import (
    Claim,
    VerificationItem,
    VerifiedCaller,
    check,
)
from callpilot.verification.policy import Tier

AARAV_DATE_OF_BIRTH = date(1988, 4, 12)
BOTH_ITEMS = (VerificationItem.DATE_OF_BIRTH, VerificationItem.ACCOUNT_LAST_FOUR)


def run_check(engine, customer_id: str, date_of_birth: date, last_four: str):
    with Session(engine) as db:
        return check(db, customer_id, Claim(date_of_birth, last_four))


def test_matching_date_of_birth_and_digits_issue_a_basic_tier_caller_for_that_customer(
    seeded_engine,
):
    result = run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "4821")

    assert result.passed is True
    assert (result.caller.customer_id, result.caller.tier) == ("cust-aarav", Tier.T1)


def test_wrong_date_of_birth_issues_no_caller(seeded_engine):
    result = run_check(seeded_engine, "cust-aarav", date(1988, 4, 13), "4821")

    assert result.passed is False
    assert result.caller is None


def test_wrong_digits_issue_no_caller(seeded_engine):
    result = run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "4822")

    assert result.passed is False
    assert result.caller is None


def test_both_items_wrong_issue_no_caller(seeded_engine):
    assert run_check(seeded_engine, "cust-aarav", date(1990, 1, 1), "0000").passed is False


def test_another_customers_correct_details_do_not_verify_this_customer(seeded_engine):
    diya_details = run_check(seeded_engine, "cust-aarav", DATES_OF_BIRTH["cust-diya"], "7364")

    assert diya_details.passed is False


def test_correct_date_of_birth_with_another_customers_digits_does_not_verify(seeded_engine):
    assert run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "7364").passed is False


def test_unknown_customer_fails_the_same_way_as_a_wrong_answer(seeded_engine):
    unknown = run_check(seeded_engine, "cust-nobody", AARAV_DATE_OF_BIRTH, "4821")
    wrong = run_check(seeded_engine, "cust-aarav", date(1990, 1, 1), "0000")

    assert unknown == wrong


@pytest.mark.parametrize("digits", ["482", "48211", " 4821", "4821 ", "", "abcd"])
def test_digits_must_match_exactly(seeded_engine, digits):
    assert run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, digits).passed is False


def test_every_seeded_customer_verifies_with_their_own_details(seeded_engine):
    for customer_id, _name, _phone, account_number in NOVA_BANK_CUSTOMERS:
        result = run_check(
            seeded_engine, customer_id, DATES_OF_BIRTH[customer_id], account_number[-4:]
        )

        assert result.caller.customer_id == customer_id


def test_both_items_are_always_reported_as_checked_when_it_passes(seeded_engine):
    result = run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "4821")

    assert result.items_checked == BOTH_ITEMS


def test_both_items_are_always_reported_as_checked_when_it_fails(seeded_engine):
    result = run_check(seeded_engine, "cust-aarav", date(1990, 1, 1), "4821")

    assert result.items_checked == BOTH_ITEMS


def test_a_wrong_date_of_birth_and_wrong_digits_are_indistinguishable_in_the_result(
    seeded_engine,
):
    wrong_date = run_check(seeded_engine, "cust-aarav", date(1990, 1, 1), "4821")
    wrong_digits = run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "0000")

    assert wrong_date == wrong_digits


def test_a_verified_caller_cannot_be_constructed_directly():
    with pytest.raises(PermissionError):
        VerifiedCaller(customer_id="cust-aarav", tier=Tier.T1)


def test_a_verified_caller_cannot_be_forged_with_a_made_up_issuer():
    with pytest.raises(PermissionError):
        VerifiedCaller(customer_id="cust-aarav", tier=Tier.T1, _issued_by=object())


def test_a_verified_caller_cannot_be_promoted_after_it_is_issued(seeded_engine):
    caller = run_check(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, "4821").caller

    with pytest.raises(AttributeError):
        caller.customer_id = "cust-diya"
