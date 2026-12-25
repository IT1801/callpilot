from sqlalchemy import Engine, update
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock
from callpilot.collections import attempts
from callpilot.collections.models import Campaign, CampaignStatus
from callpilot.conversation.outbound import AttemptOutcome


def recover_after_restart(engine: Engine, audit: AuditTrail, clock: Clock) -> None:
    """A restart ends every run: unfinished attempts fail (and still count), running campaigns stop."""
    for attempt_id in attempts.pending_attempt_ids(engine):
        attempts.settle_attempt(engine, audit, clock, attempt_id, AttemptOutcome.FAILED)
    with Session(engine) as db:
        db.exec(
            update(Campaign)
            .where(Campaign.status == CampaignStatus.RUNNING)
            .values(status=CampaignStatus.STOPPED)
        )
        db.commit()
