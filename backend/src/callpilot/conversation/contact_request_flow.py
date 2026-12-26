from collections.abc import Mapping

from callpilot.conversation import outbound_lines
from callpilot.conversation.outbound import ContactRequestKind
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome

NOT_A_CONTACT_REQUEST = ToolOutcome({"error": "That action is not available right now."})


def handle_record_contact_request_tool(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    try:
        kind = ContactRequestKind(str(arguments.get("kind")))
    except ValueError:
        return NOT_A_CONTACT_REQUEST
    return _record(environment, session, kind)


def handle_record_contact_request(
    environment: ToolEnvironment, session: CallSession
) -> ToolOutcome:
    """Code only: the caller's own words matched the narrow phrase list."""
    kind, session.heard_contact_request = session.heard_contact_request, None
    if kind is None:
        return NOT_A_CONTACT_REQUEST
    return _record(environment, session, kind)


def handle_leave_callback(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    """Code only: the caller turned down a person now, or asked for a callback."""
    session.request_callback()
    return ToolOutcome.spoken("callback_requested", outbound_lines.CALLBACK_ARRANGED)


def _record(
    environment: ToolEnvironment, session: CallSession, kind: ContactRequestKind
) -> ToolOutcome:
    session.note_contact_request(kind)
    environment.outbound.link.place_hold(kind, session.tier.value)
    return ToolOutcome.spoken("noted", outbound_lines.contact_request_reply(kind))
