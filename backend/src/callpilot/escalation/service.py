import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import Engine, update
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.banking import accounts
from callpilot.clock import Clock, as_utc, utc_now
from callpilot.escalation.handover import HandoverContext, HandoverNarrative, stored_handover
from callpilot.escalation.models import CallbackCause, Escalation, EscalationStatus
from callpilot.escalation.urgency import is_urgent

EscalationPublisher = Callable[[dict], None]


class EscalationService:
    def __init__(
        self,
        engine: Engine,
        audit: AuditTrail,
        publish: EscalationPublisher,
        clock: Clock = utc_now,
    ):
        self._engine = engine
        self._audit = audit
        self._publish = publish
        self._clock = clock

    def create(
        self,
        call_id: str,
        customer_id: str,
        context: HandoverContext,
        narrative: HandoverNarrative,
        waiting_since: datetime,
    ) -> str:
        escalation_id = uuid.uuid4().hex[:12]
        urgent = is_urgent(context)
        escalation = Escalation(
            id=escalation_id,
            call_id=call_id,
            customer_id=customer_id,
            reason=context.reason,
            tier=context.tier,
            waiting_since=as_utc(waiting_since),
            reason_text=narrative.reason_text,
            ai_summary=narrative.ai_summary,
            suggested_next_step=narrative.suggested_next_step,
            handover=stored_handover(context),
            is_urgent=urgent,
            card_block_intent=context.card_block.intent if context.card_block else None,
        )
        with Session(self._engine) as db:
            db.add(escalation)
            db.commit()
            customer = accounts.find_customer(db, customer_id)
        self._audit.record(
            "escalation.created",
            call_id,
            escalation_id=escalation_id,
            reason=context.reason.value,
            reason_text=narrative.reason_text,
            is_urgent=str(urgent).lower(),
        )
        self._publish(
            {
                "type": "escalation.created",
                "escalationId": escalation_id,
                "callId": call_id,
                "customerName": customer.name,
                "isUrgent": urgent,
            }
        )
        return escalation_id

    def mark_callback_needed(self, escalation_id: str, cause: CallbackCause) -> bool:
        """Moves a waiting escalation to callback needed; False when it was no longer waiting."""
        with Session(self._engine) as db:
            call_id = db.get(Escalation, escalation_id).call_id
            changed = db.exec(
                update(Escalation)
                .where(
                    Escalation.id == escalation_id, Escalation.status == EscalationStatus.WAITING
                )
                .values(
                    status=EscalationStatus.CALLBACK_NEEDED,
                    wait_stopped_at=as_utc(self._clock()),
                )
            ).rowcount
            db.commit()
        if not changed:
            return False
        self._audit.record(
            "escalation.callback_needed", call_id, escalation_id=escalation_id, cause=cause.value
        )
        self._publish(
            {
                "type": "escalation.updated",
                "escalationId": escalation_id,
                "callId": call_id,
                "status": EscalationStatus.CALLBACK_NEEDED.value,
            }
        )
        return True
