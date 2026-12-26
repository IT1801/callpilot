from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock, as_utc
from callpilot.collections.models import ContactHold, HoldReason


def place_hold(
    engine: Engine,
    audit: AuditTrail,
    clock: Clock,
    customer_id: str,
    reason: HoldReason,
    call_id: str,
    campaign_id: str,
    tier: str,
) -> bool:
    """A permanent hold, one per borrower: the first stays. Every request is audited."""
    is_new = _insert_unless_held(engine, clock, customer_id, reason, call_id, campaign_id)
    audit.record(
        "contact_hold.placed",
        call_id,
        customer_id=customer_id,
        campaign_id=campaign_id,
        reason=reason.value,
        tier=tier,
    )
    return is_new


def _insert_unless_held(
    engine: Engine,
    clock: Clock,
    customer_id: str,
    reason: HoldReason,
    call_id: str,
    campaign_id: str,
) -> bool:
    hold = ContactHold(
        customer_id=customer_id,
        reason=reason,
        call_id=call_id,
        campaign_id=campaign_id,
        created_at=as_utc(clock()),
    )
    with Session(engine) as db:
        if db.get(ContactHold, customer_id) is not None:
            return False
        db.add(hold)
        try:
            db.commit()
        except IntegrityError:
            return False
    return True
