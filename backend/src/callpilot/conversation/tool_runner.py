from collections.abc import Callable, Mapping

from callpilot.conversation import lines
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_handlers import (
    NOT_AVAILABLE,
    handle_decline_out_of_scope,
    handle_get_balance,
    handle_get_next_emi,
    handle_get_recent_transactions,
    handle_request_human,
)
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.conversation.tools import tools_for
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
}


def run_tool(
    environment: ToolEnvironment, session: CallSession, name: str, arguments: Mapping
) -> ToolOutcome:
    handler = TOOL_HANDLERS.get(name)
    if handler is None or not _is_permitted(session, name):
        return _refuse(environment, session, name)
    session.note_agent_action(name)
    return handler(environment, session, arguments)


def _refuse(environment: ToolEnvironment, session: CallSession, name: str) -> ToolOutcome:
    known_name = name if name in TOOL_HANDLERS else UNKNOWN_TOOL
    environment.record_refusal(known_name, session.state.value)
    session.refused_tool_calls_this_turn += 1
    if session.refused_tool_calls_this_turn >= MAX_REFUSED_TOOL_CALLS_PER_TURN:
        session.note_person_offered()
        return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)
    return NOT_AVAILABLE


def _is_permitted(session: CallSession, name: str) -> bool:
    is_offered_in_this_state = name in {tool.name for tool in tools_for(session.state)}
    return is_offered_in_this_state and allows(name, session.tier)
