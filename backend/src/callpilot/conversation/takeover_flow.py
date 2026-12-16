from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from callpilot.clock import Clock, as_utc
from callpilot.conversation.handover_flow import HandoverFlow
from callpilot.conversation.models import RecordedTurn, Speaker
from callpilot.conversation.session import CallSession
from callpilot.escalation.models import EscalationReason, TakeoverEnd
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.takeover import Supervisor, TakeoverService

UNDO_WINDOW = timedelta(seconds=8)
SUPERVISOR_CONNECT_GRACE = timedelta(seconds=10)


class TakeoverRecording(Protocol):
    def record_turn(
        self, session: CallSession, speaker: Speaker, text: str
    ) -> RecordedTurn | None: ...

    def mark_completed(self) -> None: ...


class UndoOutcome(StrEnum):
    UNDONE = "undone"
    NOT_YOUR_TAKEOVER = "not_your_takeover"
    WINDOW_CLOSED = "window_closed"


@dataclass(frozen=True)
class TakeoverServices:
    escalations: TakeoverService
    presence: SupervisorPresence


@dataclass
class _ActiveTakeover:
    supervisor: Supervisor
    escalation_id: str
    accepted_at: datetime
    is_supervisor_connected: bool = False
    ended_by: TakeoverEnd | None = None


class TakeoverFlow:
    """One call's takeover: the AI goes quiet, a supervisor speaks, and it ends only with the call."""

    def __init__(
        self,
        session: CallSession,
        recorder: TakeoverRecording,
        handover: HandoverFlow,
        clock: Clock,
        services: TakeoverServices,
    ):
        self._session = session
        self._recorder = recorder
        self._handover = handover
        self._clock = clock
        self._services = services
        self._active: _ActiveTakeover | None = None
        self.last_end: TakeoverEnd | None = None

    @property
    def is_active(self) -> bool:
        return self._active is not None

    @property
    def needs_recording_reminder(self) -> bool:
        return self._session.escalation_reason is EscalationReason.CONSENT_REFUSED

    def is_taken_by(self, user_id: int) -> bool:
        return self._active is not None and self._active.supervisor.user_id == user_id

    def begin(self, supervisor: Supervisor, escalation_id: str) -> None:
        self._active = _ActiveTakeover(supervisor, escalation_id, self._now())
        self._session.hand_over_to_supervisor()
        self._handover.pause_hold()
        self._services.presence.start_takeover(supervisor.user_id)

    def mark_supervisor_connected(self) -> None:
        if self._active is not None:
            self._active.is_supervisor_connected = True

    def undo(self, user_id: int) -> UndoOutcome:
        if not self.is_taken_by(user_id):
            return UndoOutcome.NOT_YOUR_TAKEOVER
        if self._now() - self._active.accepted_at > UNDO_WINDOW:
            return UndoOutcome.WINDOW_CLOSED
        self._return_to_hold()
        return UndoOutcome.UNDONE

    def release_if_supervisor_never_connected(self) -> bool:
        active = self._active
        if active is None or active.is_supervisor_connected:
            return False
        if self._now() - active.accepted_at < SUPERVISOR_CONNECT_GRACE:
            return False
        self._return_to_hold()
        return True

    def note_ended_by(self, cause: TakeoverEnd) -> None:
        if self._active is not None and self._active.ended_by is None:
            self._active.ended_by = cause

    def record_supervisor_turn(self, text: str) -> RecordedTurn | None:
        return self._recorder.record_turn(self._session, Speaker.SUPERVISOR, text)

    def settle(self) -> TakeoverEnd | None:
        """Runs when the call is over: the escalation is resolved and the supervisor is free again."""
        active, self._active = self._active, None
        if active is None:
            return None
        cause = active.ended_by or TakeoverEnd.CALLER_DISCONNECTED
        self.last_end = cause
        self._services.escalations.resolve(active.escalation_id, cause)
        self._services.presence.end_takeover(active.supervisor.user_id)
        self._recorder.mark_completed()
        return cause

    def _return_to_hold(self) -> None:
        active, self._active = self._active, None
        self._services.escalations.release(active.escalation_id, active.supervisor)
        self._services.presence.end_takeover(active.supervisor.user_id)
        self._session.return_to_hold()
        self._handover.restart_hold()

    def _now(self) -> datetime:
        return as_utc(self._clock())
