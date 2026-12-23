import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from callpilot.banking.models import (
    Account,
    Card,
    CardBlock,
    CardBlockReason,
    CardStatus,
    CardType,
)
from callpilot.banking.verified_caller import VerifiedCallerRef, require_step_up
from callpilot.clock import as_utc

REFERENCE_PREFIX = "REF-"
REFERENCE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
REFERENCE_BODY_LENGTH = 8
MAX_REFERENCE_ATTEMPTS = 3


class CardBlockFailed(Exception):
    """Nothing was blocked: the cards changed under us, or no free reference was found."""


@dataclass(frozen=True)
class BlockedCard:
    card_type: CardType
    last_four: str


@dataclass(frozen=True)
class CardBlockResult:
    reference: str
    cards: tuple[BlockedCard, ...]


def generate_reference(choose: Callable[[str], str] = secrets.choice) -> str:
    body = "".join(choose(REFERENCE_ALPHABET) for _ in range(REFERENCE_BODY_LENGTH))
    return REFERENCE_PREFIX + body


def block_cards(
    db: Session,
    caller: VerifiedCallerRef,
    card_ids: Sequence[str],
    reason: CardBlockReason,
    call_id: str,
    now: datetime,
    new_reference: Callable[[], str] = generate_reference,
) -> CardBlockResult:
    customer_id = require_step_up(caller)
    if not card_ids:
        raise ValueError("At least one card is needed to block")
    for _ in range(MAX_REFERENCE_ATTEMPTS):
        reference = new_reference()
        try:
            return _block_once(db, customer_id, card_ids, reason, call_id, now, reference)
        except IntegrityError:
            db.rollback()
    raise CardBlockFailed("No free reference was found")


def _block_once(
    db: Session,
    customer_id: str,
    card_ids: Sequence[str],
    reason: CardBlockReason,
    call_id: str,
    now: datetime,
    reference: str,
) -> CardBlockResult:
    cards = _cards_of(db, customer_id, card_ids)
    db.add(
        CardBlock(
            reference=reference,
            call_id=call_id,
            customer_id=customer_id,
            reason=reason,
            blocked_at=as_utc(now),
        )
    )
    db.flush()
    changed = _mark_blocked(db, customer_id, card_ids, reference, now)
    if changed != len(card_ids):
        db.rollback()
        raise CardBlockFailed("A card was no longer active")
    db.commit()
    return CardBlockResult(reference, tuple(BlockedCard(c.type, c.last_four) for c in cards))


def _cards_of(db: Session, customer_id: str, card_ids: Sequence[str]) -> list[Card]:
    statement = (
        select(Card)
        .join(Account, Card.account_id == Account.id)
        .where(Account.customer_id == customer_id, col(Card.id).in_(card_ids))
        .order_by(Card.type, Card.id)
    )
    return list(db.exec(statement))


def _mark_blocked(
    db: Session, customer_id: str, card_ids: Sequence[str], reference: str, now: datetime
) -> int:
    own_account = select(Account.id).where(Account.customer_id == customer_id)
    result = db.exec(
        update(Card)
        .where(
            col(Card.id).in_(card_ids),
            col(Card.account_id).in_(own_account),
            Card.status == CardStatus.ACTIVE,
        )
        .values(status=CardStatus.BLOCKED, blocked_at=as_utc(now), block_reference=reference)
    )
    return result.rowcount
