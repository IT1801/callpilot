from sqlmodel import Session, select

from callpilot.banking.models import Account, Card, CardStatus
from callpilot.banking.verified_caller import VerifiedCallerRef, require_step_up


def list_cards(db: Session, caller: VerifiedCallerRef) -> list[Card]:
    statement = (
        select(Card)
        .join(Account, Card.account_id == Account.id)
        .where(Account.customer_id == require_step_up(caller))
        .order_by(Card.type, Card.id)
    )
    return list(db.exec(statement))


def is_active(card: Card) -> bool:
    return card.status is CardStatus.ACTIVE
