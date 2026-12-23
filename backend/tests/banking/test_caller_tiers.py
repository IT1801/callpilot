"""What each verification tier lets banking serve."""

import pytest
from sqlmodel import Session

from callpilot.banking import account_reads
from callpilot.banking.verified_caller import require_step_up, require_verified
from tests.card_support import t1_caller, t2_caller


@pytest.mark.parametrize("make_caller", [t1_caller, t2_caller], ids=["T1", "T2"])
def test_require_verified_accepts_both_verified_tiers(seeded_engine, make_caller):
    assert require_verified(make_caller(seeded_engine, "cust-diya")) == "cust-diya"


def test_require_verified_refuses_a_caller_that_is_not_verified():
    with pytest.raises(PermissionError):
        require_verified(None)


def test_require_step_up_accepts_only_the_passcode_tier(seeded_engine):
    assert require_step_up(t2_caller(seeded_engine, "cust-diya")) == "cust-diya"


def test_require_step_up_refuses_a_basic_verified_caller(seeded_engine):
    with pytest.raises(PermissionError):
        require_step_up(t1_caller(seeded_engine, "cust-diya"))


def test_a_caller_who_passed_the_passcode_can_still_read_the_balance(seeded_engine):
    with Session(seeded_engine) as db:
        paise = account_reads.get_available_balance_paise(db, t2_caller(seeded_engine, "cust-diya"))

    assert paise == 4_820_000


def test_a_caller_who_passed_the_passcode_can_still_read_transactions_and_emi(seeded_engine):
    caller = t2_caller(seeded_engine, "cust-diya")
    with Session(seeded_engine) as db:
        transactions = account_reads.get_recent_transactions(db, caller, 5)
        emi = account_reads.get_next_emi(db, caller)

    assert [t.description for t in transactions] == ["Grocery store", "Freelance payment"]
    assert emi is not None
