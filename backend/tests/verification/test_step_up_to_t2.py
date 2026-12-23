"""Only verification.check can make a T2 caller, and only from an issued T1 caller."""

from dataclasses import dataclass

import pytest

from callpilot.verification.check import VerifiedCaller, step_up
from callpilot.verification.passcode import PasscodeOutcome
from callpilot.verification.policy import Tier
from tests.card_support import t1_caller, t2_caller


@dataclass
class LookAlikeCaller:
    customer_id: str = "cust-diya"
    tier: str = "T1"


def test_an_issued_basic_caller_with_a_passed_passcode_becomes_tier_two(seeded_engine):
    caller = step_up(t1_caller(seeded_engine, "cust-diya"), PasscodeOutcome.PASSED)

    assert (caller.customer_id, caller.tier) == ("cust-diya", Tier.T2)


@pytest.mark.parametrize(
    "outcome", [PasscodeOutcome.WRONG, PasscodeOutcome.EXPIRED, PasscodeOutcome.NO_CODE]
)
def test_any_outcome_other_than_passed_gives_no_caller(seeded_engine, outcome):
    assert step_up(t1_caller(seeded_engine, "cust-diya"), outcome) is None


def test_a_hand_built_tier_two_caller_is_rejected():
    with pytest.raises(PermissionError):
        VerifiedCaller(customer_id="cust-diya", tier=Tier.T2)


def test_a_hand_built_caller_with_a_made_up_issuer_is_rejected():
    with pytest.raises(PermissionError):
        VerifiedCaller(customer_id="cust-diya", tier=Tier.T2, _issued_by=object())


def test_a_look_alike_basic_caller_cannot_be_stepped_up():
    assert step_up(LookAlikeCaller(), PasscodeOutcome.PASSED) is None


def test_no_caller_cannot_be_stepped_up():
    assert step_up(None, PasscodeOutcome.PASSED) is None


def test_a_caller_who_is_already_tier_two_cannot_be_stepped_up_again(seeded_engine):
    assert step_up(t2_caller(seeded_engine, "cust-diya"), PasscodeOutcome.PASSED) is None


def test_the_stepped_up_caller_keeps_the_same_customer(seeded_engine):
    caller = step_up(t1_caller(seeded_engine, "cust-karan"), PasscodeOutcome.PASSED)

    assert caller.customer_id == "cust-karan"
