"""Which tiers may take the card-block actions."""

import pytest

from callpilot.verification.policy import Action, Tier, allows


@pytest.mark.parametrize("tier", [Tier.T0, Tier.T1])
def test_blocking_a_card_is_refused_below_the_passcode_tier(tier):
    assert allows(Action.BLOCK_CARD, tier) is False


def test_blocking_a_card_is_allowed_at_the_passcode_tier():
    assert allows(Action.BLOCK_CARD, Tier.T2) is True


@pytest.mark.parametrize("tier", [Tier.T0, Tier.T1, Tier.T2])
def test_the_caller_can_always_start_a_card_block_request(tier):
    assert allows(Action.START_CARD_BLOCK, tier) is True


@pytest.mark.parametrize(
    "action", [Action.GET_BALANCE, Action.GET_RECENT_TRANSACTIONS, Action.GET_NEXT_EMI]
)
def test_the_passcode_tier_keeps_the_account_reads(action):
    assert allows(action, Tier.T2) is True


@pytest.mark.parametrize(
    "action", [Action.GET_BALANCE, Action.GET_RECENT_TRANSACTIONS, Action.GET_NEXT_EMI]
)
def test_the_account_reads_are_still_refused_before_verification(action):
    assert allows(action, Tier.T0) is False


def test_an_action_the_policy_has_never_heard_of_is_refused_at_every_tier():
    assert [allows("wire_money", tier) for tier in Tier] == [False, False, False]
