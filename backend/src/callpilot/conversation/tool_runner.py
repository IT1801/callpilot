from collections.abc import Callable, Mapping

from callpilot.conversation import lines
from callpilot.conversation.card_block_flow import handle_block_card
from callpilot.conversation.contact_request_flow import (
    handle_leave_callback,
    handle_record_contact_request,
    handle_record_contact_request_tool,
)
from callpilot.conversation.outbound_handlers import (
    handle_answer_right_party,
    handle_ask_call_purpose,
    handle_outbound_decline,
)
from callpilot.conversation.promise_flow import (
    handle_decline_to_promise,
    handle_decline_to_promise_tool,
    handle_propose_promise,
    handle_record_promise,
)
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_handlers import (
    NOT_AVAILABLE,
    handle_choose_card_to_block,
    handle_decline_out_of_scope,
    handle_get_balance,
    handle_get_next_emi,
    handle_get_recent_transactions,
    handle_request_human,
    handle_resend_passcode,
    handle_start_card_block,
)
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.conversation.verification_flow import handle_collect_verification
from callpilot.verification.policy import Action, allows

MAX_REFUSED_TOOL_CALLS_PER_TURN = 2
UNKNOWN_TOOL = "unknown"

ToolHandler = Callable[[ToolEnvironment, CallSession, Mapping], ToolOutcome]

TOOL_HANDLERS: dict[str, ToolHandler] = {
    Action.COLLECT_VERIFICATION: handle_collect_verification,
    Action.REQUEST_HUMAN: handle_request_human,
    Action.DECLINE_OUT_OF_SCOPE: handle_decline_out_of_scope,
    Action.GET_BALANCE: handle_get_balance,
    Action.GET_RECENT_TRANSACTIONS: handle_get_recent_transactions,
    Action.GET_NEXT_EMI: handle_get_next_emi,
    Action.START_CARD_BLOCK: handle_start_card_block,
    Action.RESEND_PASSCODE: handle_resend_passcode,
    Action.CHOOSE_CARD_TO_BLOCK: handle_choose_card_to_block,
    Action.ANSWER_RIGHT_PARTY: handle_answer_right_party,
    Action.OUTBOUND_DECLINE: handle_outbound_decline,
    Action.ASK_CALL_PURPOSE: handle_ask_call_purpose,
    Action.RECORD_CONTACT_REQUEST: handle_record_contact_request_tool,
    Action.PROPOSE_PROMISE: handle_propose_promise,
    Action.DECLINE_TO_PROMISE: handle_decline_to_promise_tool,
}

CodeActionHandler = Callable[[ToolEnvironment, CallSession], ToolOutcome]


def _without_arguments(handler: ToolHandler) -> CodeActionHandler:
    return lambda environment, session: handler(environment, session, {})


CODE_ACTION_HANDLERS: dict[str, CodeActionHandler] = {
    Action.BLOCK_CARD: handle_block_card,
    Action.RESEND_PASSCODE: _without_arguments(handle_resend_passcode),
    Action.REQUEST_HUMAN: _without_arguments(handle_request_human),
    Action.ANSWER_RIGHT_PARTY: _without_arguments(handle_answer_right_party),
    Action.RECORD_PROMISE: handle_record_promise,
    Action.DECLINE_TO_PROMISE: handle_decline_to_promise,
    Action.RECORD_CONTACT_REQUEST: handle_record_contact_request,
    Action.LEAVE_CALLBACK: handle_leave_callback,
}

CONTACT_REQUEST_ACTIONS = frozenset(
    {Action.RECORD_CONTACT_REQUEST, Action.LEAVE_CALLBACK, Action.REQUEST_HUMAN}
)

CODE_ONLY_ACTIONS_BY_STATE: dict[CallState, frozenset[str]] = {
    CallState.CONFIRMING_CARD_BLOCK: frozenset({Action.BLOCK_CARD, Action.REQUEST_HUMAN}),
    CallState.T2_VERIFIED: CONTACT_REQUEST_ACTIONS,
    CallState.RIGHT_PARTY_CHECK: frozenset({Action.ANSWER_RIGHT_PARTY}),
    CallState.COLLECTING_VERIFICATION: CONTACT_REQUEST_ACTIONS,
    CallState.CONFIRMING_PROMISE: CONTACT_REQUEST_ACTIONS
    | {Action.RECORD_PROMISE, Action.DECLINE_TO_PROMISE},
    CallState.AWAITING_PASSCODE: CONTACT_REQUEST_ACTIONS | {Action.RESEND_PASSCODE},
}


def run_tool(
    environment: ToolEnvironment, session: CallSession, name: str, arguments: Mapping
) -> ToolOutcome:
    handler = TOOL_HANDLERS.get(name)
    if handler is None or not _is_permitted(session, name):
        return _refuse(environment, session, name)
    session.note_agent_action(name)
    return handler(environment, session, arguments)


def run_code_action(environment: ToolEnvironment, session: CallSession, name: str) -> ToolOutcome:
    """Runs an action only code may start, under the same tier policy as the model's tools."""
    handler = CODE_ACTION_HANDLERS.get(name)
    is_allowed_now = name in CODE_ONLY_ACTIONS_BY_STATE.get(session.state, frozenset())
    if handler is None or not is_allowed_now or not allows(name, session.tier):
        return _refuse(environment, session, name)
    session.note_agent_action(name)
    return handler(environment, session)


def _refuse(environment: ToolEnvironment, session: CallSession, name: str) -> ToolOutcome:
    known_name = name if name in TOOL_HANDLERS or name in CODE_ACTION_HANDLERS else UNKNOWN_TOOL
    environment.record_refusal(known_name, session.state.value)
    session.refused_tool_calls_this_turn += 1
    if session.refused_tool_calls_this_turn >= MAX_REFUSED_TOOL_CALLS_PER_TURN:
        session.note_person_offered()
        return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)
    return NOT_AVAILABLE


def _is_permitted(session: CallSession, name: str) -> bool:
    is_offered_in_this_state = name in {tool.name for tool in session.offered_tools()}
    return is_offered_in_this_state and allows(name, session.tier)
