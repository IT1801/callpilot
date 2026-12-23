from dataclasses import dataclass, field

from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    properties: dict = field(default_factory=dict)
    required: tuple[str, ...] = ()


COLLECT_VERIFICATION = ToolSpec(
    name=Action.COLLECT_VERIFICATION.value,
    description=(
        "Start or continue verifying the caller. Call it whenever the caller wants account "
        "information or says anything about verifying. Pass only the items the caller clearly "
        "said. Leave out an item you could not make out."
    ),
    properties={
        "date_of_birth": {
            "type": "string",
            "description": "The caller's date of birth as YYYY-MM-DD.",
        },
        "account_last_four": {
            "type": "string",
            "description": "The last 4 digits of the caller's account number, digits only.",
        },
    },
)

REQUEST_HUMAN = ToolSpec(
    name=Action.REQUEST_HUMAN.value,
    description="Connect the caller to a person. Use when the caller asks for or accepts a person.",
)

DECLINE_OUT_OF_SCOPE = ToolSpec(
    name=Action.DECLINE_OUT_OF_SCOPE.value,
    description=(
        "Use when the caller asks for anything other than balance, recent transactions, the "
        "next EMI due date or blocking a card. Tells the caller you can't help and offers a "
        "person."
    ),
)

GET_BALANCE = ToolSpec(
    name=Action.GET_BALANCE.value,
    description="Get the caller's available balance in Indian Rupees.",
)

GET_RECENT_TRANSACTIONS = ToolSpec(
    name=Action.GET_RECENT_TRANSACTIONS.value,
    description=(
        "Get the caller's last 3 transactions. Set more to true only after the caller asks "
        "for more, to get up to 2 further transactions."
    ),
    properties={"more": {"type": "boolean", "description": "True to get up to 2 more."}},
)

GET_NEXT_EMI = ToolSpec(
    name=Action.GET_NEXT_EMI.value,
    description="Get the caller's next EMI due date and amount, if they have an active loan.",
)

START_CARD_BLOCK = ToolSpec(
    name=Action.START_CARD_BLOCK.value,
    description=(
        "Call this whenever the caller says a card is lost, stolen, missing or being used by "
        "someone else, or asks to block or cancel a card. Pass the reason. The system verifies "
        "the caller and blocks the card itself, so you never see card details. Never say "
        "whether the caller has a card."
    ),
    properties={
        "reason": {
            "type": "string",
            "enum": ["lost", "stolen", "suspected_fraud"],
            "description": (
                "lost: the caller cannot find the card. stolen: someone took it. "
                "suspected_fraud: the caller thinks someone is using the card or its details."
            ),
        }
    },
    required=("reason",),
)

RESEND_PASSCODE = ToolSpec(
    name=Action.RESEND_PASSCODE.value,
    description=(
        "Send the caller a new one-time passcode by text message. Call it when the caller says "
        "the code did not arrive, they did not get the text message, they lost it, or they ask "
        "you to send the code again or to send a new code. It takes no arguments. The system "
        "sends the code itself, so you never see it. Never ask for the code or say any digits."
    ),
)

CHOOSE_CARD_TO_BLOCK = ToolSpec(
    name=Action.CHOOSE_CARD_TO_BLOCK.value,
    description=(
        "Call this when the caller says which card they want blocked, for example 'the credit "
        "one', 'debit', 'the one ending 5501', 'both' or 'all of them'. Pass what the caller "
        "said. The system finds the card itself, so you do not need the card list or to read card numbers back. Before the caller is fully verified you never see card data. Never guess or "
        "add card details the caller did not say."
    ),
    properties={
        "selection": {
            "type": "string",
            "description": (
                "The caller's own words picking the card: 'debit', 'credit', the 4 digits they "
                "said as digits, or 'all' when they want every card blocked."
            ),
        }
    },
    required=("selection",),
)

BEFORE_VERIFICATION_TOOLS = (
    COLLECT_VERIFICATION,
    START_CARD_BLOCK,
    REQUEST_HUMAN,
    DECLINE_OUT_OF_SCOPE,
)
ACCOUNT_AND_CARD_TOOLS = (
    GET_BALANCE,
    GET_RECENT_TRANSACTIONS,
    GET_NEXT_EMI,
    START_CARD_BLOCK,
    REQUEST_HUMAN,
    DECLINE_OUT_OF_SCOPE,
)

FULLY_VERIFIED_TOOLS = (
    GET_BALANCE,
    GET_RECENT_TRANSACTIONS,
    GET_NEXT_EMI,
    CHOOSE_CARD_TO_BLOCK,
    START_CARD_BLOCK,
    REQUEST_HUMAN,
    DECLINE_OUT_OF_SCOPE,
)

TOOLS_BY_STATE: dict[CallState, tuple[ToolSpec, ...]] = {
    CallState.T0_OPEN: BEFORE_VERIFICATION_TOOLS,
    CallState.COLLECTING_VERIFICATION: BEFORE_VERIFICATION_TOOLS,
    CallState.T1_VERIFIED: ACCOUNT_AND_CARD_TOOLS,
    CallState.AWAITING_PASSCODE: (RESEND_PASSCODE, REQUEST_HUMAN, DECLINE_OUT_OF_SCOPE),
    CallState.T2_VERIFIED: FULLY_VERIFIED_TOOLS,
}


COLLECTING_FOR_A_CARD_BLOCK_TOOLS = (COLLECT_VERIFICATION, REQUEST_HUMAN, DECLINE_OUT_OF_SCOPE)


def tools_for(state: CallState, has_card_block_request: bool = False) -> tuple[ToolSpec, ...]:
    if state is CallState.COLLECTING_VERIFICATION and has_card_block_request:
        return COLLECTING_FOR_A_CARD_BLOCK_TOOLS
    return TOOLS_BY_STATE.get(state, ())
