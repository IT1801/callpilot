import pytest

from callpilot.verification.policy import Action, Tier, allows

ACCOUNT_ACTIONS = [Action.GET_BALANCE, Action.GET_RECENT_TRANSACTIONS, Action.GET_NEXT_EMI]
OPEN_ACTIONS = [Action.COLLECT_VERIFICATION, Action.REQUEST_HUMAN, Action.DECLINE_OUT_OF_SCOPE]


@pytest.mark.parametrize("action", ACCOUNT_ACTIONS)
def test_account_actions_are_refused_to_an_unverified_caller(action):
    assert allows(action, Tier.T0) is False


@pytest.mark.parametrize("action", ACCOUNT_ACTIONS)
def test_account_actions_are_allowed_to_a_basic_verified_caller(action):
    assert allows(action, Tier.T1) is True


@pytest.mark.parametrize("action", OPEN_ACTIONS)
@pytest.mark.parametrize("tier", [Tier.T0, Tier.T1])
def test_actions_that_reveal_nothing_are_allowed_at_every_tier(action, tier):
    assert allows(action, tier) is True


@pytest.mark.parametrize(
    "action", ["transfer_funds", "get_card_pin", "", "GET_BALANCE", "get_balance "]
)
@pytest.mark.parametrize("tier", [Tier.T0, Tier.T1])
def test_unknown_or_near_miss_action_names_are_refused_at_every_tier(action, tier):
    assert allows(action, tier) is False


def test_plain_string_action_names_are_judged_the_same_as_enum_members():
    assert allows("get_balance", Tier.T0) is False
    assert allows("get_balance", Tier.T1) is True
