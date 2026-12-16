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
        "Use when the caller asks for anything other than balance, recent transactions or the "
        "next EMI due date. Tells the caller you can't help and offers a person."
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

BEFORE_VERIFICATION_TOOLS = (COLLECT_VERIFICATION, REQUEST_HUMAN, DECLINE_OUT_OF_SCOPE)

TOOLS_BY_STATE: dict[CallState, tuple[ToolSpec, ...]] = {
    CallState.T0_OPEN: BEFORE_VERIFICATION_TOOLS,
    CallState.COLLECTING_VERIFICATION: BEFORE_VERIFICATION_TOOLS,
    CallState.T1_VERIFIED: (
        GET_BALANCE,
        GET_RECENT_TRANSACTIONS,
        GET_NEXT_EMI,
        REQUEST_HUMAN,
        DECLINE_OUT_OF_SCOPE,
    ),
}


def tools_for(state: CallState) -> tuple[ToolSpec, ...]:
    return TOOLS_BY_STATE.get(state, ())
