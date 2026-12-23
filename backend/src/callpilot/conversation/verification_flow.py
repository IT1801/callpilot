import re
from collections.abc import Mapping
from datetime import date

from sqlmodel import Session

from callpilot.conversation import lines
from callpilot.conversation.passcode_flow import begin_passcode
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.verification.check import LAST_FOUR_LENGTH, Claim, VerificationItem, check

DATE_OF_BIRTH_ARGUMENT = "date_of_birth"
LAST_FOUR_ARGUMENT = "account_last_four"


def handle_collect_verification(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.start_collecting_verification()
    date_of_birth = parse_date_of_birth(arguments.get(DATE_OF_BIRTH_ARGUMENT))
    last_four = parse_last_four(arguments.get(LAST_FOUR_ARGUMENT))
    session.hear_verification_items(date_of_birth, last_four)
    environment.mask_heard_values(date_of_birth, last_four)
    unreadable = _unreadable_items(arguments, date_of_birth, last_four)
    if unreadable or _lacks_an_item(session):
        return _ask_again(session, unreadable)
    return _verify(environment, session)


def parse_date_of_birth(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def parse_last_four(value: object) -> str | None:
    digits = re.sub(r"\D", "", str(value))
    return digits if len(digits) == LAST_FOUR_LENGTH else None


def _unreadable_items(
    arguments: Mapping, date_of_birth: date | None, last_four: str | None
) -> set[VerificationItem]:
    unreadable = set()
    if arguments.get(DATE_OF_BIRTH_ARGUMENT) and date_of_birth is None:
        unreadable.add(VerificationItem.DATE_OF_BIRTH)
    if arguments.get(LAST_FOUR_ARGUMENT) and last_four is None:
        unreadable.add(VerificationItem.ACCOUNT_LAST_FOUR)
    return unreadable


def _lacks_an_item(session: CallSession) -> bool:
    return session.heard_date_of_birth is None or session.heard_last_four is None


def _ask_again(session: CallSession, unreadable: set[VerificationItem]) -> ToolOutcome:
    lacks_date_of_birth = session.heard_date_of_birth is None
    lacks_last_four = session.heard_last_four is None
    if not lacks_date_of_birth and not lacks_last_four:
        line = _repeat_line_for(unreadable)
    elif lacks_date_of_birth and lacks_last_four:
        line = lines.REPEAT_BOTH_ITEMS if unreadable else lines.ASK_FOR_BOTH_ITEMS
    elif lacks_date_of_birth:
        is_repeat = VerificationItem.DATE_OF_BIRTH in unreadable
        line = lines.REPEAT_DATE_OF_BIRTH if is_repeat else lines.ASK_FOR_DATE_OF_BIRTH
    else:
        is_repeat = VerificationItem.ACCOUNT_LAST_FOUR in unreadable
        line = lines.REPEAT_LAST_FOUR if is_repeat else lines.ASK_FOR_LAST_FOUR
    return ToolOutcome.spoken("need_more_details", line)


def _repeat_line_for(unreadable: set[VerificationItem]) -> str:
    if VerificationItem.DATE_OF_BIRTH in unreadable:
        return lines.REPEAT_DATE_OF_BIRTH
    return lines.REPEAT_LAST_FOUR


def _verify(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    claim = Claim(session.heard_date_of_birth, session.heard_last_four)
    with Session(environment.engine) as db:
        result = check(db, session.customer_id, claim)
    environment.record_verification(result)
    if result.caller is None:
        session.mark_verification_failed()
        return ToolOutcome.spoken("not_verified", lines.COULD_NOT_VERIFY)
    session.mark_verified(result.caller)
    if session.card_block is not None and environment.card_block is not None:
        return begin_passcode(environment, session)
    return ToolOutcome.spoken("verified", lines.VERIFIED)
