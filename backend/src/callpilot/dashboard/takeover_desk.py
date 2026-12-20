import asyncio
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from callpilot.conversation.takeover_flow import UndoOutcome
from callpilot.dashboard.schemas import TakeoverRefusalCode
from callpilot.escalation.models import EscalationStatus
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.takeover import (
    AlreadyTaken,
    EscalationNotFound,
    NotAcceptable,
    Supervisor,
    TakeoverService,
)

SupervisorTicketIssuer = Callable[[str, int], str]

END_CALL_WAIT_SECONDS = 5.0

REFUSAL_MESSAGES = {
    TakeoverRefusalCode.SUPERVISOR_IN_TAKEOVER: (
        "You are already in a takeover. End that call before accepting another."
    ),
    TakeoverRefusalCode.CALLER_LEFT: "Caller has left the call",
    TakeoverRefusalCode.ALREADY_RESOLVED: "This escalation is already resolved.",
    TakeoverRefusalCode.NOT_YOUR_TAKEOVER: "This takeover belongs to another supervisor.",
    TakeoverRefusalCode.UNDO_WINDOW_CLOSED: "The undo window has closed.",
}


class LiveCallHandle(Protocol):
    """What the dashboard may do to a call that is running now."""

    call_id: str
    needs_recording_reminder: bool

    async def begin_takeover(self, supervisor: Supervisor, escalation_id: str) -> None: ...

    async def undo_takeover(self, user_id: int) -> UndoOutcome: ...

    async def end_call(self, user_id: int) -> bool: ...

    async def wait_until_finished(self, timeout_seconds: float) -> bool: ...


class LiveCallFinder(Protocol):
    def find(self, call_id: str) -> LiveCallHandle | None: ...


@dataclass(frozen=True)
class TakeoverStarted:
    audio_ticket: str
    recording_reminder: bool


@dataclass(frozen=True)
class Refused:
    code: TakeoverRefusalCode
    message: str
    taken_over_by: str | None = None


@dataclass(frozen=True)
class Done:
    pass


def refused(code: TakeoverRefusalCode) -> Refused:
    return Refused(code, REFUSAL_MESSAGES[code])


class TakeoverDesk:
    """Decides what a supervisor's accept, undo or end-call does; the HTTP layer only translates."""

    def __init__(
        self,
        escalations: TakeoverService,
        presence: SupervisorPresence,
        live_calls: LiveCallFinder,
        issue_supervisor_ticket: SupervisorTicketIssuer,
    ):
        self._escalations = escalations
        self._presence = presence
        self._live_calls = live_calls
        self._issue_supervisor_ticket = issue_supervisor_ticket
        self._accept_locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def accept(
        self, escalation_id: str, supervisor: Supervisor
    ) -> TakeoverStarted | Refused | EscalationNotFound:
        async with self._accept_locks[supervisor.user_id]:
            if self._presence.is_in_takeover(supervisor.user_id):
                return refused(TakeoverRefusalCode.SUPERVISOR_IN_TAKEOVER)
            live = self._live_call_of(escalation_id)
            if isinstance(live, (Refused, EscalationNotFound)):
                return live
            return await self._accept_on_live_call(escalation_id, supervisor, live)

    async def undo(self, escalation_id: str, user_id: int) -> Done | Refused | EscalationNotFound:
        live = self._live_call_of(escalation_id)
        if isinstance(live, (Refused, EscalationNotFound)):
            return live
        outcome = await live.undo_takeover(user_id)
        if outcome is UndoOutcome.UNDONE:
            return Done()
        if outcome is UndoOutcome.WINDOW_CLOSED:
            return refused(TakeoverRefusalCode.UNDO_WINDOW_CLOSED)
        return refused(TakeoverRefusalCode.NOT_YOUR_TAKEOVER)

    async def end_call(
        self, escalation_id: str, user_id: int
    ) -> Done | Refused | EscalationNotFound:
        live = self._live_call_of(escalation_id)
        if isinstance(live, (Refused, EscalationNotFound)):
            return live
        if not await live.end_call(user_id):
            return refused(TakeoverRefusalCode.NOT_YOUR_TAKEOVER)
        await live.wait_until_finished(END_CALL_WAIT_SECONDS)
        return Done()

    async def _accept_on_live_call(
        self, escalation_id: str, supervisor: Supervisor, live: LiveCallHandle
    ) -> TakeoverStarted | Refused:
        outcome = self._escalations.accept(escalation_id, supervisor)
        if isinstance(outcome, AlreadyTaken):
            return Refused(
                TakeoverRefusalCode.ALREADY_TAKEN_OVER,
                f"Already taken over by {outcome.by}",
                taken_over_by=outcome.by,
            )
        if isinstance(outcome, NotAcceptable):
            return _refusal_for_status(outcome.status)
        await live.begin_takeover(supervisor, escalation_id)
        ticket = self._issue_supervisor_ticket(live.call_id, supervisor.user_id)
        return TakeoverStarted(ticket, live.needs_recording_reminder)

    def _live_call_of(self, escalation_id: str) -> LiveCallHandle | Refused | EscalationNotFound:
        call_id = self._escalations.call_id_of(escalation_id)
        if call_id is None:
            return EscalationNotFound()
        live = self._live_calls.find(call_id)
        return live if live is not None else refused(TakeoverRefusalCode.CALLER_LEFT)


def _refusal_for_status(status: EscalationStatus) -> Refused:
    if status is EscalationStatus.RESOLVED:
        return refused(TakeoverRefusalCode.ALREADY_RESOLVED)
    return refused(TakeoverRefusalCode.CALLER_LEFT)
