from enum import StrEnum


class Tier(StrEnum):
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"


class Action(StrEnum):
    COLLECT_VERIFICATION = "collect_verification"
    REQUEST_HUMAN = "request_human"
    DECLINE_OUT_OF_SCOPE = "decline_out_of_scope"
    GET_BALANCE = "get_balance"
    GET_RECENT_TRANSACTIONS = "get_recent_transactions"
    GET_NEXT_EMI = "get_next_emi"
    START_CARD_BLOCK = "start_card_block"
    RESEND_PASSCODE = "resend_passcode"
    CHOOSE_CARD_TO_BLOCK = "choose_card_to_block"
    BLOCK_CARD = "block_card"
    ANSWER_RIGHT_PARTY = "answer_right_party"
    ASK_CALL_PURPOSE = "ask_call_purpose"
    RECORD_CONTACT_REQUEST = "record_contact_request"
    OUTBOUND_DECLINE = "outbound_decline"
    PROPOSE_PROMISE = "propose_promise"
    DECLINE_TO_PROMISE = "decline_to_promise"
    RECORD_PROMISE = "record_promise"
    LEAVE_CALLBACK = "leave_callback"


TIERS_LOW_TO_HIGH = (Tier.T0, Tier.T1, Tier.T2)

MINIMUM_TIER_BY_ACTION: dict[str, Tier] = {
    Action.COLLECT_VERIFICATION: Tier.T0,
    Action.REQUEST_HUMAN: Tier.T0,
    Action.DECLINE_OUT_OF_SCOPE: Tier.T0,
    Action.GET_BALANCE: Tier.T1,
    Action.GET_RECENT_TRANSACTIONS: Tier.T1,
    Action.GET_NEXT_EMI: Tier.T1,
    Action.START_CARD_BLOCK: Tier.T0,
    Action.RESEND_PASSCODE: Tier.T1,
    Action.CHOOSE_CARD_TO_BLOCK: Tier.T2,
    Action.BLOCK_CARD: Tier.T2,
    Action.ANSWER_RIGHT_PARTY: Tier.T0,
    Action.ASK_CALL_PURPOSE: Tier.T0,
    Action.RECORD_CONTACT_REQUEST: Tier.T0,
    Action.OUTBOUND_DECLINE: Tier.T0,
    Action.PROPOSE_PROMISE: Tier.T2,
    Action.DECLINE_TO_PROMISE: Tier.T2,
    Action.RECORD_PROMISE: Tier.T2,
    Action.LEAVE_CALLBACK: Tier.T0,
}


def allows(action: str, tier: Tier) -> bool:
    minimum_tier = MINIMUM_TIER_BY_ACTION.get(action)
    if minimum_tier is None:
        return False
    return TIERS_LOW_TO_HIGH.index(tier) >= TIERS_LOW_TO_HIGH.index(minimum_tier)
