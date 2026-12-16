from enum import StrEnum


class Tier(StrEnum):
    T0 = "T0"
    T1 = "T1"


class Action(StrEnum):
    COLLECT_VERIFICATION = "collect_verification"
    REQUEST_HUMAN = "request_human"
    DECLINE_OUT_OF_SCOPE = "decline_out_of_scope"
    GET_BALANCE = "get_balance"
    GET_RECENT_TRANSACTIONS = "get_recent_transactions"
    GET_NEXT_EMI = "get_next_emi"


TIERS_LOW_TO_HIGH = (Tier.T0, Tier.T1)

MINIMUM_TIER_BY_ACTION: dict[str, Tier] = {
    Action.COLLECT_VERIFICATION: Tier.T0,
    Action.REQUEST_HUMAN: Tier.T0,
    Action.DECLINE_OUT_OF_SCOPE: Tier.T0,
    Action.GET_BALANCE: Tier.T1,
    Action.GET_RECENT_TRANSACTIONS: Tier.T1,
    Action.GET_NEXT_EMI: Tier.T1,
}


def allows(action: str, tier: Tier) -> bool:
    minimum_tier = MINIMUM_TIER_BY_ACTION.get(action)
    if minimum_tier is None:
        return False
    return TIERS_LOW_TO_HIGH.index(tier) >= TIERS_LOW_TO_HIGH.index(minimum_tier)
