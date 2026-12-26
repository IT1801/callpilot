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
from callpilot.conversation.card_block import parse_card_block_reason
from callpilot.conversation.card_block_flow import choose_card_to_block, offer_card_to_block
from callpilot.conversation.passcode_flow import (
    begin_passcode,
    end_verification_over_expired_code,
    resend_passcode,
)
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Tier

NOT_AVAILABLE = ToolOutcome({"error": "That action is not available right now."})

AccountRead = Callable[[Session, VerifiedCallerRef], dict]


def handle_request_human(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    if session.is_answering_resend_offer:
        end_verification_over_expired_code(environment, session)
        session.mark_awaiting_human(EscalationReason.PASSCODE_EXPIRED)
    elif session.is_answering_fraud_review_offer:
        session.mark_awaiting_human(EscalationReason.FRAUD_REVIEW)
    elif session.is_answering_contact_offer:
        session.mark_awaiting_human(session.contact_escalation_reason)
    else:
        session.mark_awaiting_human(session.reason_for_person_requested_now())
    return ToolOutcome.spoken("connecting_to_person", lines.CONNECTING_TO_PERSON)


def handle_resend_passcode(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    if environment.card_block is None:
        return NOT_AVAILABLE
    return resend_passcode(environment, session)


def handle_decline_out_of_scope(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    session.note_person_offered()
    return ToolOutcome.spoken("declined", lines.CANNOT_HELP_OFFER_PERSON)


def handle_start_card_block(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    if environment.card_block is None:
        return NOT_AVAILABLE
    reason = parse_card_block_reason(arguments.get("reason"))
    if reason is None:
        return ToolOutcome.spoken("need_reason", lines.ASK_CARD_BLOCK_REASON)
    session.request_card_block(reason)
    environment.card_block.records.card_block_requested(reason)
    return _continue_card_block(environment, session)


def _continue_card_block(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    if session.tier is Tier.T2:
        return ToolOutcome.spoken("confirming_card", offer_card_to_block(environment, session))
    if session.tier is Tier.T1:
        return begin_passcode(environment, session)
    session.start_collecting_verification()
    return ToolOutcome.spoken("verification_needed", lines.VERIFY_BEFORE_BLOCKING)


def handle_choose_card_to_block(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    if environment.card_block is None or session.card_block is None:
        return NOT_AVAILABLE
    return choose_card_to_block(environment, session, arguments.get("selection", ""))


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
