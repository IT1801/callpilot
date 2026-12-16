from dataclasses import dataclass

from sqlalchemy import Engine, update
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus, TakeoverEnd
from callpilot.escalation.service import EscalationPublisher


@dataclass(frozen=True)
class Supervisor:
    user_id: int
    name: str


@dataclass(frozen=True)
class Accepted:
    call_id: str
    reason: EscalationReason


@dataclass(frozen=True)
class AlreadyTaken:
    by: str


@dataclass(frozen=True)
class NotAcceptable:
    status: EscalationStatus


@dataclass(frozen=True)
class EscalationNotFound:
    pass


AcceptOutcome = Accepted | AlreadyTaken | NotAcceptable | EscalationNotFound


class TakeoverService:
    """Moves an escalation between waiting, taken over and resolved, one conditional update each."""

    def __init__(self, engine: Engine, audit: AuditTrail, publish: EscalationPublisher):
        self._engine = engine
        self._audit = audit
        self._publish = publish

    def call_id_of(self, escalation_id: str) -> str | None:
        escalation = self._load(escalation_id)
        return None if escalation is None else escalation.call_id

    def accept(self, escalation_id: str, supervisor: Supervisor) -> AcceptOutcome:
        """The first supervisor to accept a waiting escalation wins; everyone else is told who."""
        changed = self._update(
            escalation_id,
            Escalation.status == EscalationStatus.WAITING,
            status=EscalationStatus.TAKEN_OVER,
            taken_over_by_id=supervisor.user_id,
            taken_over_by_name=supervisor.name,
        )
        escalation = self._load(escalation_id)
        if escalation is None:
            return EscalationNotFound()
        if not changed:
            return _why_not_accepted(escalation)
        self._audit.record(
            "takeover.started",
            escalation.call_id,
            escalation_id=escalation_id,
            supervisor_id=str(supervisor.user_id),
            supervisor_name=supervisor.name,
        )
        self._publish_update(escalation, takenOverBy=supervisor.name)
        return Accepted(escalation.call_id, escalation.reason)

    def release(self, escalation_id: str, supervisor: Supervisor) -> bool:
        """Undo: the escalation goes back to waiting, but only for the supervisor who took it."""
        changed = self._update(
            escalation_id,
            Escalation.status == EscalationStatus.TAKEN_OVER,
            Escalation.taken_over_by_id == supervisor.user_id,
            status=EscalationStatus.WAITING,
            taken_over_by_id=None,
            taken_over_by_name=None,
        )
        if not changed:
            return False
        escalation = self._load(escalation_id)
        self._audit.record(
            "takeover.undone",
            escalation.call_id,
            escalation_id=escalation_id,
            supervisor_id=str(supervisor.user_id),
            supervisor_name=supervisor.name,
        )
        self._publish_update(escalation)
        return True

    def resolve(self, escalation_id: str, cause: TakeoverEnd) -> bool:
        changed = self._update(
            escalation_id,
            Escalation.status == EscalationStatus.TAKEN_OVER,
            status=EscalationStatus.RESOLVED,
        )
        if not changed:
            return False
        escalation = self._load(escalation_id)
        self._audit.record(
            "takeover.ended",
            escalation.call_id,
            escalation_id=escalation_id,
            supervisor_id=str(escalation.taken_over_by_id),
            cause=cause.value,
        )
        self._publish_update(
            escalation, takenOverBy=escalation.taken_over_by_name, cause=cause.value
        )
        return True

    def _update(self, escalation_id: str, *conditions, **values) -> bool:
        with Session(self._engine) as db:
            changed = db.exec(
                update(Escalation)
                .where(Escalation.id == escalation_id, *conditions)
                .values(**values)
            ).rowcount
            db.commit()
        return bool(changed)

    def _load(self, escalation_id: str) -> Escalation | None:
        with Session(self._engine) as db:
            return db.get(Escalation, escalation_id)

    def _publish_update(self, escalation: Escalation, **extra: str | None) -> None:
        self._publish(
            {
                "type": "escalation.updated",
                "escalationId": escalation.id,
                "callId": escalation.call_id,
                "status": escalation.status.value,
                **extra,
            }
        )


def _why_not_accepted(escalation: Escalation) -> AlreadyTaken | NotAcceptable:
    if escalation.status is EscalationStatus.TAKEN_OVER:
        return AlreadyTaken(escalation.taken_over_by_name)
    return NotAcceptable(escalation.status)
