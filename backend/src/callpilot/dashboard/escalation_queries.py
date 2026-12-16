from datetime import datetime

from sqlmodel import Session, col, select

from callpilot.banking.models import Account, Customer
from callpilot.clock import as_utc
from callpilot.conversation.masking import mask_account_number
from callpilot.conversation.models import Tier
from callpilot.dashboard.schemas import (
    EscalationCard,
    EscalationDetail,
    HandoverSummaryOut,
    HandoverTurnOut,
    VerificationTimelineEntryOut,
)
from callpilot.escalation.models import Escalation, EscalationStatus

INBOX_STATUSES = (EscalationStatus.WAITING, EscalationStatus.CALLBACK_NEEDED)


def list_inbox(db: Session, now: datetime) -> list[EscalationCard]:
    statement = (
        select(Escalation, Customer, Account)
        .join(Customer, Escalation.customer_id == Customer.id)
        .join(Account, Account.customer_id == Customer.id)
        .where(col(Escalation.status).in_(INBOX_STATUSES))
        .order_by(Escalation.waiting_since, Escalation.id)
    )
    return [_to_card(*row, now) for row in db.exec(statement)]


def find_escalation_detail(
    db: Session, escalation_id: str, now: datetime
) -> EscalationDetail | None:
    statement = (
        select(Escalation, Customer, Account)
        .join(Customer, Escalation.customer_id == Customer.id)
        .join(Account, Account.customer_id == Customer.id)
        .where(Escalation.id == escalation_id)
    )
    row = db.exec(statement).first()
    if row is None:
        return None
    card = _to_card(*row, now)
    return EscalationDetail(**card.model_dump(), handover_summary=_to_summary(row[0]))


def _to_card(
    escalation: Escalation, customer: Customer, account: Account, now: datetime
) -> EscalationCard:
    waiting_since = as_utc(escalation.waiting_since)
    return EscalationCard(
        id=escalation.id,
        call_id=escalation.call_id,
        customer_name=customer.name,
        masked_account=mask_account_number(account.account_number),
        tier=Tier(escalation.tier),
        reason=escalation.reason,
        reason_text=escalation.reason_text,
        status=escalation.status,
        waiting_since=waiting_since,
        wait_seconds=max(0, int((as_utc(now) - waiting_since).total_seconds())),
        taken_over_by=escalation.taken_over_by_name,
        taken_over_by_id=escalation.taken_over_by_id,
    )


def _to_summary(escalation: Escalation) -> HandoverSummaryOut:
    stored = escalation.handover
    return HandoverSummaryOut(
        ai_summary=escalation.ai_summary,
        verification_timeline=[
            VerificationTimelineEntryOut(**entry) for entry in stored["verification_timeline"]
        ],
        agent_actions=stored["agent_actions"],
        last_turns=[HandoverTurnOut(**turn) for turn in stored["last_turns"]],
        suggested_next_step=escalation.suggested_next_step,
    )
