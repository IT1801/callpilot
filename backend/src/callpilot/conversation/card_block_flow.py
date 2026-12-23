from collections.abc import Callable, Sequence
from datetime import datetime

from sqlmodel import Session

from callpilot.banking import accounts
from callpilot.banking.card_blocks import CardBlockFailed, CardBlockResult, block_cards
from callpilot.banking.cards import is_active, list_cards
from callpilot.banking.models import Card, CardBlockReason
from callpilot.conversation import lines
from callpilot.conversation.card_block import (
    describe_blocked,
    describe_card,
    join_descriptions,
    spoken_reference,
)
from callpilot.conversation.card_selection import CardSelection, select_cards
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.escalation.models import EscalationReason
from callpilot.messaging.card_block_text import card_block_text

CARD_BLOCKED_ACTION = "card_blocked"


def offer_card_to_block(environment: ToolEnvironment, session: CallSession) -> str:
    """Moves the call on for the caller's active cards and returns what the agent says."""
    active = _active_cards(environment, session)
    if not active:
        return _no_active_card(session)
    if len(active) > 1:
        return lines.which_card_to_block(join_descriptions(_describe_all(active)))
    return _ask_to_confirm(session, active, lines.confirm_card_to_block)


def choose_card_to_block(
    environment: ToolEnvironment, session: CallSession, selection: object
) -> ToolOutcome:
    cards = _all_cards(environment, session)
    active = [card for card in cards if is_active(card)]
    if not active:
        return ToolOutcome.spoken("no_active_card", _no_active_card(session))
    chosen = select_cards(selection, cards)
    if chosen.active:
        return ToolOutcome.spoken(
            "confirming_card", _confirm_chosen_and_note_blocked(session, chosen)
        )
    if chosen.blocked:
        blocked = join_descriptions(_describe_all(chosen.blocked))
        return ToolOutcome.spoken(
            "already_blocked", lines.card_already_blocked(blocked, len(chosen.blocked) > 1)
        )
    return ToolOutcome.spoken("no_match", _could_not_match(session, active))


def handle_block_card(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    request, services = session.card_block, environment.card_block
    caller = session.verified_caller
    blocked_at = services.clock()
    try:
        with Session(environment.engine) as db:
            result = block_cards(
                db,
                caller,
                request.card_ids,
                request.reason,
                session.call_id,
                blocked_at,
                services.new_reference,
            )
            phone = accounts.find_customer(db, caller.customer_id).phone
    except CardBlockFailed:
        services.records.card_block_failed("could_not_block")
        session.mark_awaiting_human(EscalationReason.CARD_BLOCK_FAILED)
        return ToolOutcome.spoken("failed", lines.CARD_BLOCK_FAILED)
    services.records.card_blocked(caller.customer_id, request.reason, result)
    services.send_text(caller.customer_id, phone, _confirmation_text(result, blocked_at))
    session.mark_card_block_done(result.reference)
    if _is_suspected_fraud(session):
        session.offer_fraud_review()
    return ToolOutcome.spoken("blocked", _blocked_line(session, result), _blocked_action(result))


def _active_cards(environment: ToolEnvironment, session: CallSession) -> list[Card]:
    return [card for card in _all_cards(environment, session) if is_active(card)]


def _all_cards(environment: ToolEnvironment, session: CallSession) -> list[Card]:
    with Session(environment.engine) as db:
        return list_cards(db, session.verified_caller)


def _no_active_card(session: CallSession) -> str:
    session.note_person_offered()
    return lines.NO_ACTIVE_CARD


def _describe_all(cards: Sequence[Card]) -> list[str]:
    return [describe_card(card.type, card.last_four) for card in cards]


def _ask_to_confirm(session: CallSession, cards: Sequence[Card], ask: Callable[[str], str]) -> str:
    label = join_descriptions(_describe_all(cards))
    session.confirm_card_block(tuple(card.id for card in cards), label)
    return ask(label)


def _confirm_chosen(session: CallSession, cards: Sequence[Card]) -> str:
    return _ask_to_confirm(
        session, cards, lambda label: lines.confirm_chosen_cards(label, len(cards) > 1, len(cards))
    )


def _confirm_chosen_and_note_blocked(session: CallSession, chosen: CardSelection) -> str:
    confirmation = _confirm_chosen(session, chosen.active)
    if not chosen.blocked:
        return confirmation
    blocked = join_descriptions(_describe_all(chosen.blocked))
    return f"{lines.also_already_blocked(blocked, len(chosen.blocked) > 1)} {confirmation}"


def _could_not_match(session: CallSession, active: Sequence[Card]) -> str:
    if len(active) == 1:
        return _ask_to_confirm(session, active, lines.could_not_match_only_card)
    return lines.could_not_match_card(join_descriptions(_describe_all(active)))


def _confirmation_text(result: CardBlockResult, blocked_at: datetime) -> str:
    descriptions = [describe_blocked(card) for card in result.cards]
    return card_block_text(descriptions, blocked_at, result.reference)


def _blocked_line(session: CallSession, result: CardBlockResult) -> str:
    cards = join_descriptions([describe_blocked(card) for card in result.cards])
    reference = spoken_reference(result.reference)
    closing = lines.FRAUD_REVIEW_OFFER if _is_suspected_fraud(session) else lines.ANYTHING_ELSE
    return lines.card_blocked(cards, reference, closing, len(result.cards) > 1)


def _is_suspected_fraud(session: CallSession) -> bool:
    return session.card_block.reason is CardBlockReason.SUSPECTED_FRAUD


def _blocked_action(result: CardBlockResult) -> dict:
    return {
        "kind": CARD_BLOCKED_ACTION,
        "reference": result.reference,
        "cards": [
            {"type": card.card_type.value, "lastFour": card.last_four} for card in result.cards
        ],
    }
