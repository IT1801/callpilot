from callpilot.conversation.states import CallState
from callpilot.conversation.tools import (
    COLLECT_VERIFICATION,
    GET_BALANCE,
    GET_NEXT_EMI,
    GET_RECENT_TRANSACTIONS,
    REQUEST_HUMAN,
    RESEND_PASSCODE,
    ToolSpec,
)
from callpilot.verification.policy import Action

RIGHT_PARTY_ANSWERS = (
    "it_is_me",
    "not_available",
    "third_party",
    "wrong_number",
    "unclear",
    "asks_why",
)
CARD_BLOCK_TOPIC = "card_block"
OTHER_TOPIC = "other"

ANSWER_RIGHT_PARTY = ToolSpec(
    name=Action.ANSWER_RIGHT_PARTY.value,
    description=(
        "Record who answered, after the agent asked whether it is speaking with the person "
        "it called. Call it with their answer."
    ),
    properties={
        "answer": {
            "type": "string",
            "enum": list(RIGHT_PARTY_ANSWERS),
            "description": (
                "it_is_me: they are that person. not_available: that person is not there. "
                "third_party: someone else answered, for example a relative. wrong_number: they "
                "do not know that person. asks_why: they ask why they are being called. "
                "unclear: you could not tell."
            ),
        }
    },
    required=("answer",),
)

OUTBOUND_DECLINE = ToolSpec(
    name=Action.OUTBOUND_DECLINE.value,
    description=(
        "Use for anything you cannot do on this call. Tells the caller you can't help and "
        "offers a person. Set topic to card_block when the caller asks to block or cancel a "
        "card, and to other for everything else."
    ),
    properties={
        "topic": {
            "type": "string",
            "enum": [CARD_BLOCK_TOPIC, OTHER_TOPIC],
            "description": "card_block for a card request, other for anything else.",
        }
    },
    required=("topic",),
)

PROPOSE_PROMISE = ToolSpec(
    name=Action.PROPOSE_PROMISE.value,
    description=(
        "Call it when the caller has clearly said both how much they will pay and the date. "
        "The system checks the values and records nothing itself: it reads them back and asks "
        "the caller to confirm. Never call it with an amount or date the caller did not give."
    ),
    properties={
        "amount_rupees": {
            "type": "integer",
            "description": "The whole rupees the caller will pay, as a number.",
        },
        "promise_date": {
            "type": "string",
            "description": "The date the caller will pay, as YYYY-MM-DD.",
        },
    },
    required=("amount_rupees", "promise_date"),
)

RIGHT_PARTY_TOOLS = (ANSWER_RIGHT_PARTY, REQUEST_HUMAN)
COLLECTING_TOOLS = (COLLECT_VERIFICATION, REQUEST_HUMAN, OUTBOUND_DECLINE)
AWAITING_PASSCODE_TOOLS = (RESEND_PASSCODE, REQUEST_HUMAN, OUTBOUND_DECLINE)
PROMISE_TOOLS = (
    PROPOSE_PROMISE,
    GET_BALANCE,
    GET_RECENT_TRANSACTIONS,
    GET_NEXT_EMI,
    REQUEST_HUMAN,
    OUTBOUND_DECLINE,
)

OUTBOUND_TOOLS_BY_STATE: dict[CallState, tuple[ToolSpec, ...]] = {
    CallState.RIGHT_PARTY_CHECK: RIGHT_PARTY_TOOLS,
    CallState.COLLECTING_VERIFICATION: COLLECTING_TOOLS,
    CallState.AWAITING_PASSCODE: AWAITING_PASSCODE_TOOLS,
    CallState.T2_VERIFIED: PROMISE_TOOLS,
}


def outbound_tools_for(state: CallState) -> tuple[ToolSpec, ...]:
    return OUTBOUND_TOOLS_BY_STATE.get(state, ())
