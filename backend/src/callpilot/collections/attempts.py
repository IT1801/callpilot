from datetime import datetime

from sqlalchemy import Engine, update
from sqlmodel import Session, col, select

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock, as_utc
from callpilot.collections.models import CallAttempt, CampaignBorrower
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail


def start_attempt(
    engine: Engine, audit: AuditTrail, clock: Clock, borrower: CampaignBorrower
) -> int:
    """Saves the attempt before the softphone rings, so a restart can never free up another one."""
    attempt = CallAttempt(
        campaign_id=borrower.campaign_id,
        campaign_borrower_id=borrower.id,
        customer_id=borrower.customer_id,
        dialled_at=as_utc(clock()),
    )
    with Session(engine) as db:
        db.add(attempt)
        db.exec(
            update(CampaignBorrower)
            .where(CampaignBorrower.id == borrower.id)
            .values(last_skip_reason=None)
        )
        db.commit()
        db.refresh(attempt)
        attempt_id = attempt.id
    audit.record(
        "call_attempt.started",
        campaign_id=borrower.campaign_id,
        customer_id=borrower.customer_id,
    )
    return attempt_id


def link_call(engine: Engine, attempt_id: int, call_id: str) -> None:
    with Session(engine) as db:
        db.exec(update(CallAttempt).where(CallAttempt.id == attempt_id).values(call_id=call_id))
        db.commit()


def settle_attempt(
    engine: Engine,
    audit: AuditTrail,
    clock: Clock,
    attempt_id: int,
    outcome: AttemptOutcome,
    detail: OutcomeDetail | None = None,
) -> bool:
    """Gives a still-pending attempt its outcome; False when it already had one."""
    settled_at: datetime = as_utc(clock())
    with Session(engine) as db:
        changed = db.exec(
            update(CallAttempt)
            .where(CallAttempt.id == attempt_id, col(CallAttempt.outcome).is_(None))
            .values(outcome=outcome, detail=detail, settled_at=settled_at)
        ).rowcount
        db.commit()
        attempt = db.get(CallAttempt, attempt_id)
        campaign_id, customer_id, call_id = (
            attempt.campaign_id,
            attempt.customer_id,
            attempt.call_id,
        )
    if changed:
        audit.record(
            "call_attempt.outcome",
            call_id,
            campaign_id=campaign_id,
            customer_id=customer_id,
            outcome=outcome.value,
            **({"detail": detail.value} if detail else {}),
        )
    return bool(changed)


def dial_times_for_customer(engine: Engine, customer_id: str) -> list[datetime]:
    """Every attempt of this customer, from all campaigns, whatever its outcome."""
    statement = select(CallAttempt.dialled_at).where(CallAttempt.customer_id == customer_id)
    with Session(engine) as db:
        return list(db.exec(statement))


def pending_attempt_ids(engine: Engine) -> list[int]:
    with Session(engine) as db:
        return list(db.exec(select(CallAttempt.id).where(col(CallAttempt.outcome).is_(None))))
