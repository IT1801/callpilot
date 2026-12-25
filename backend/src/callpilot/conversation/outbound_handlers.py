from collections.abc import Mapping

from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.outbound_tools import CARD_BLOCK_TOPIC
from callpilot.conversation.session import CallSession
from callpilot.conversation.state_machine import move
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome

IT_IS_ME = "it_is_me"


def handle_answer_right_party(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    """Only a clear "it's me" goes on; any other answer, or none, is treated as not available."""
    if arguments.get("answer") == IT_IS_ME:
        move(session, CallState.COLLECTING_VERIFICATION)
        return ToolOutcome.spoken("verifying", lines.ASK_FOR_BOTH_ITEMS)
    environment.outbound.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)
    return ToolOutcome.spoken("not_available", outbound_lines.NOT_AVAILABLE_GOODBYE, ends_call=True)


def handle_outbound_decline(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.note_person_offered()
    if arguments.get("topic") == CARD_BLOCK_TOPIC:
        return ToolOutcome.spoken("declined", outbound_lines.CARD_BLOCK_CALL_THE_BANK)
    return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)
