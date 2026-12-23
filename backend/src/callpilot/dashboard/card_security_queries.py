from sqlmodel import Session, col, select

from callpilot.audit.trail import AuditEvent
from callpilot.banking.models import Card, CardBlock, Customer
from callpilot.clock import to_ist_iso
from callpilot.conversation.models import Call
from callpilot.dashboard.schemas import CallType, CardBlockRow, FailedAttemptRow, FailedStep

FAILED_ATTEMPT_KINDS = ("verification.result", "passcode.outcome")


def list_card_blocks(db: Session) -> list[CardBlockRow]:
    statement = (
        select(CardBlock, Card, Customer)
        .join(Card, Card.block_reference == CardBlock.reference)
        .join(Customer, CardBlock.customer_id == Customer.id)
        .order_by(col(CardBlock.blocked_at).desc(), CardBlock.reference, Card.id)
    )
    return [_to_block_row(*row) for row in db.exec(statement)]


def list_failed_verifications(db: Session) -> list[FailedAttemptRow]:
    statement = (
        select(AuditEvent, Call, Customer)
        .join(Call, AuditEvent.call_id == Call.id)
        .join(Customer, Call.customer_id == Customer.id)
        .where(col(AuditEvent.kind).in_(FAILED_ATTEMPT_KINDS))
        .order_by(col(AuditEvent.id).desc())
    )
    rows = []
    for event, call, customer in db.exec(statement):
        step = _failed_step(event)
        if step is not None:
            rows.append(_to_failed_row(event, call, customer, step))
    return rows


def _to_block_row(block: CardBlock, card: Card, customer: Customer) -> CardBlockRow:
    return CardBlockRow(
        call_id=block.call_id,
        customer_name=customer.name,
        card_type=card.type,
        last_four=card.last_four,
        reason=block.reason,
        reference=block.reference,
        blocked_at_ist=to_ist_iso(block.blocked_at),
    )


def _failed_step(event: AuditEvent) -> FailedStep | None:
    result = event.details.get("result")
    if event.kind == "verification.result":
        return FailedStep.DATE_OF_BIRTH_AND_DIGITS if result == "failed" else None
    if result == "wrong":
        return FailedStep.PASSCODE_WRONG
    if result == "expired" and event.details.get("ends_verification") == "true":
        return FailedStep.PASSCODE_EXPIRED
    return None


def _to_failed_row(
    event: AuditEvent, call: Call, customer: Customer, step: FailedStep
) -> FailedAttemptRow:
    return FailedAttemptRow(
        call_id=call.id,
        customer_name=customer.name,
        call_type=CallType.CARD_BLOCK if call.card_block_intent else CallType.ACCOUNT_QUERY,
        failed_step=step,
        at_ist=event.occurred_at_ist,
    )
