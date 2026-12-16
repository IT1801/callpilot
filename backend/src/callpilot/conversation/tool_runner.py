from collections.abc import Callable, Mapping

from callpilot.conversation.session import CallSession
from callpilot.conversation.tools import tools_for

ToolHandler = Callable[[CallSession, Mapping], dict]

TOOL_HANDLERS: dict[str, ToolHandler] = {}

NOT_AVAILABLE = {"error": "That action is not available right now."}


def run_tool(session: CallSession, name: str, arguments: Mapping) -> dict:
    allowed_names = {tool.name for tool in tools_for(session.state)}
    handler = TOOL_HANDLERS.get(name)
    if name not in allowed_names or handler is None:
        return NOT_AVAILABLE
    return handler(session, arguments)
