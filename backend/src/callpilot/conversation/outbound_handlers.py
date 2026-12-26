from collections.abc import Mapping

from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.outbound_tools import (
    ASKS_WHY,
    CARD_BLOCK_TOPIC,
    IT_IS_ME,
    UNCLEAR,
    WRONG_NUMBER,
)
from callpilot.conversation.session import CallSession
from callpilot.conversation.state_machine import move
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome


def handle_answer_right_party(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    """Only a clear "it's me" goes on; a missing or unrecognised answer is not available."""
    answer = arguments.get("answer")
    first_name = session.outbound.first_name
    if answer == IT_IS_ME:
        move(session, CallState.COLLECTING_VERIFICATION)
        return ToolOutcome.spoken("verifying", lines.ASK_FOR_BOTH_ITEMS)
    if answer == ASKS_WHY:
        return ToolOutcome.spoken("deferred", outbound_lines.share_once_confirmed(first_name))
    if answer == UNCLEAR and not session.right_party_reasked:
        session.right_party_reasked = True
        return ToolOutcome.spoken("asking_again", outbound_lines.ask_right_party_again(first_name))
    if answer == WRONG_NUMBER:
        environment.outbound.link.mark_wrong_number()
        return ToolOutcome.spoken(
            "wrong_number", outbound_lines.WRONG_NUMBER_APOLOGY, ends_call=True
        )
    environment.outbound.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)
    return ToolOutcome.spoken("not_available", outbound_lines.NOT_AVAILABLE_GOODBYE, ends_call=True)


def handle_ask_call_purpose(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    line = outbound_lines.share_once_confirmed(session.outbound.first_name)
    return ToolOutcome.spoken("deferred", line)


def handle_outbound_decline(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.note_person_offered()
    if arguments.get("topic") == CARD_BLOCK_TOPIC:
        return ToolOutcome.spoken("declined", outbound_lines.CARD_BLOCK_CALL_THE_BANK)
    return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)
