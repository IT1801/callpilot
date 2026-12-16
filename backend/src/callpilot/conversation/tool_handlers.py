from collections.abc import Callable, Mapping

from sqlmodel import Session

from callpilot.banking import account_reads
from callpilot.banking.verified_caller import VerifiedCallerRef
from callpilot.conversation import lines
from callpilot.conversation.answers import (
    TRANSACTIONS_FETCHED,
    balance_answer,
    emi_answer,
    transactions_answer,
)
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome

NOT_AVAILABLE = ToolOutcome({"error": "That action is not available right now."})

AccountRead = Callable[[Session, VerifiedCallerRef], dict]


def handle_request_human(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.mark_awaiting_human(session.reason_for_person_requested_now())
    return ToolOutcome.spoken("connecting_to_person", lines.CONNECTING_TO_PERSON)


def handle_decline_out_of_scope(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.note_person_offered()
    return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)


def handle_get_balance(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    return _answer_for_verified_caller(
        environment,
        session,
        lambda db, caller: balance_answer(account_reads.get_available_balance_paise(db, caller)),
    )


def handle_get_recent_transactions(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    is_asking_for_more = arguments.get("more") is True
    return _answer_for_verified_caller(
        environment,
        session,
        lambda db, caller: transactions_answer(
            account_reads.get_recent_transactions(db, caller, TRANSACTIONS_FETCHED),
            is_asking_for_more,
        ),
    )


def handle_get_next_emi(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    return _answer_for_verified_caller(
        environment,
        session,
        lambda db, caller: emi_answer(account_reads.get_next_emi(db, caller)),
    )


def _answer_for_verified_caller(
    environment: ToolEnvironment, session: CallSession, read: AccountRead
) -> ToolOutcome:
    caller = session.verified_caller
    if caller is None:
        return NOT_AVAILABLE
    with Session(environment.engine) as db:
        return ToolOutcome(read(db, caller))
