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

IT_IS_ME = "it_is_me"
NOT_AVAILABLE = "not_available"
THIRD_PARTY = "third_party"
WRONG_NUMBER = "wrong_number"
UNCLEAR = "unclear"
ASKS_WHY = "asks_why"
RIGHT_PARTY_ANSWERS = (IT_IS_ME, NOT_AVAILABLE, THIRD_PARTY, WRONG_NUMBER, UNCLEAR, ASKS_WHY)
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

ASK_CALL_PURPOSE = ToolSpec(
    name=Action.ASK_CALL_PURPOSE.value,
    description=(
        "Call it when the caller asks why they are being called, who is calling or what this "
        "is about. The system answers by itself, so you never say why."
    ),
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
            "description": (
                "The date the caller will pay, as YYYY-MM-DD. If you cannot work the date out, "
                "pass the caller's own words, such as 'next Friday' or 'the 10th'."
            ),
        },
    },
    required=("amount_rupees", "promise_date"),
)

DECLINE_TO_PROMISE = ToolSpec(
    name=Action.DECLINE_TO_PROMISE.value,
    description=(
        "Call it when the caller will not or cannot make a promise: bad_time when it is not a "
        "good time to talk, cannot_commit when they cannot say how much or when they will pay. "
        "Never call it for a caller who gave an amount and a date."
    ),
    properties={
        "reason": {
            "type": "string",
            "enum": ["bad_time", "cannot_commit"],
            "description": "bad_time: not a good time to talk. cannot_commit: cannot promise.",
        }
    },
    required=("reason",),
)

RECORD_CONTACT_REQUEST = ToolSpec(
    name=Action.RECORD_CONTACT_REQUEST.value,
    description=(
        "Call it when the caller disputes this call, says they already paid, says it is not "
        "theirs or is wrong, or asks you to stop calling, not to call again or to remove their "
        "number. Never call it for hesitation such as 'I can't pay right now'. The system "
        "replies by itself, so you never argue or say anything else."
    ),
    properties={
        "kind": {
            "type": "string",
            "enum": ["dispute", "stop_calling"],
            "description": (
                "dispute: they disagree, say they already paid or say it is not theirs. "
                "stop_calling: they ask not to be called again or to remove their number."
            ),
        }
    },
    required=("kind",),
)

RIGHT_PARTY_TOOLS = (ANSWER_RIGHT_PARTY, REQUEST_HUMAN)
COLLECTING_TOOLS = (
    COLLECT_VERIFICATION,
    RECORD_CONTACT_REQUEST,
    ASK_CALL_PURPOSE,
    REQUEST_HUMAN,
    OUTBOUND_DECLINE,
)
AWAITING_PASSCODE_TOOLS = (
    RESEND_PASSCODE,
    RECORD_CONTACT_REQUEST,
    ASK_CALL_PURPOSE,
    REQUEST_HUMAN,
    OUTBOUND_DECLINE,
)
AFTER_A_CONTACT_REQUEST_TOOLS = (RECORD_CONTACT_REQUEST, REQUEST_HUMAN, OUTBOUND_DECLINE)
PROMISE_TOOLS = (
    PROPOSE_PROMISE,
    DECLINE_TO_PROMISE,
    RECORD_CONTACT_REQUEST,
    GET_BALANCE,
    GET_RECENT_TRANSACTIONS,
    GET_NEXT_EMI,
    REQUEST_HUMAN,
    OUTBOUND_DECLINE,
)

AFTER_RIGHT_PARTY_STATES = (
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
)

OUTBOUND_TOOLS_BY_STATE: dict[CallState, tuple[ToolSpec, ...]] = {
    CallState.RIGHT_PARTY_CHECK: RIGHT_PARTY_TOOLS,
    CallState.COLLECTING_VERIFICATION: COLLECTING_TOOLS,
    CallState.AWAITING_PASSCODE: AWAITING_PASSCODE_TOOLS,
    CallState.T2_VERIFIED: PROMISE_TOOLS,
}


def outbound_tools_for(state: CallState, has_contact_request: bool = False) -> tuple[ToolSpec, ...]:
    if has_contact_request and state in AFTER_RIGHT_PARTY_STATES:
        return AFTER_A_CONTACT_REQUEST_TOOLS
    return OUTBOUND_TOOLS_BY_STATE.get(state, ())
