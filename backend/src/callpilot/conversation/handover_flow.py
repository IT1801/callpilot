import asyncio
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import Engine

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock, as_utc
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.handover_context import collect_handover_context
from callpilot.conversation.session import CallSession
from callpilot.conversation.summary import Narrator, template_narrative
from callpilot.escalation.handover import HandoverContext, HandoverNarrative
from callpilot.escalation.models import CallbackCause
from callpilot.escalation.service import EscalationService

HOLD_TIMEOUT = timedelta(minutes=2)


@dataclass(frozen=True)
class HandoverServices:
    escalations: EscalationService
    narrate: Narrator
    has_free_supervisor: Callable[[], bool]


def _callback_line(cause: CallbackCause) -> str:
    if cause is CallbackCause.CALLBACK_REQUESTED:
        return outbound_lines.CALLBACK_GOODBYE
    return lines.CALLBACK_PROMISE


class HandoverFlow:
    """Creates the call's escalation and takes the callback path when nobody can take it."""

    def __init__(
        self,
        session: CallSession,
        engine: Engine,
        audit: AuditTrail,
        clock: Clock,
        services: HandoverServices,
        abandon_call: Callable[[], None],
    ):
        self._session = session
        self._engine = engine
        self._audit = audit
        self._clock = clock
        self._services = services
        self._abandon_call = abandon_call
        self._escalation_task: asyncio.Task | None = None
        self._escalation_id: str | None = None
        self._hold_deadline: datetime | None = None
        self._pending_line: SpeakLine | None = None
        self._agent_ended_call = False

    def start_if_waiting(self) -> None:
        if self._escalation_task is None and self._session.is_waiting_for_a_person:
            self._escalation_task = asyncio.create_task(self._escalate(self._now()))

    def next_action(self) -> SpeakLine | None:
        self._expire_hold_when_due()
        line, self._pending_line = self._pending_line, None
        return line

    def pause_hold(self) -> None:
        self._hold_deadline = None
        self._pending_line = None

    def restart_hold(self) -> None:
        """After an undo the caller hears the hold line again and the 2 minutes start over."""
        if not self._services.has_free_supervisor():
            self._take_callback_path(CallbackCause.NO_SUPERVISOR_FREE)
            return
        self._hold_deadline = self._now() + HOLD_TIMEOUT
        self._pending_line = SpeakLine(lines.STILL_CONNECTING)

    def note_agent_ended_call(self) -> None:
        self._agent_ended_call = True

    async def settle(self) -> None:
        """Runs when the call is over: a caller who left while waiting leaves a callback."""
        if self._escalation_task is not None:
            await self._escalation_task
        if self._escalation_id is None and self._session.contact_request is not None:
            await self._escalate_after_the_call()
            return
        if self._escalation_id is None or self._agent_ended_call:
            return
        if self._services.escalations.mark_callback_needed(
            self._escalation_id, CallbackCause.CALLER_LEFT
        ):
            self._abandon_call()

    async def _escalate_after_the_call(self) -> None:
        """A dispute or stop request always leaves an escalation, even if the caller then left."""
        try:
            self._escalation_id = await self._create_escalation(self._now())
        except Exception as error:  # noqa: BLE001 - the request must not be lost with the call
            logger.error(
                f"call_id={self._session.call_id} escalation failed: {type(error).__name__}"
            )
            return
        marked = self._services.escalations.mark_callback_needed(
            self._escalation_id, CallbackCause.CALLER_LEFT
        )
        if marked and not self._agent_ended_call:
            self._abandon_call()

    async def _escalate(self, waiting_since: datetime) -> None:
        try:
            self._escalation_id = await self._create_escalation(waiting_since)
        except Exception as error:  # noqa: BLE001 - a caller must never be left on hold with no escalation
            logger.error(
                f"call_id={self._session.call_id} escalation failed: {type(error).__name__}"
            )
            self._pending_line = SpeakLine(
                lines.CALLBACK_PROMISE, ends_call=True, abandons_call=True
            )
            return
        if self._session.callback_requested:
            self._take_callback_path(CallbackCause.CALLBACK_REQUESTED)
        elif self._services.has_free_supervisor():
            self._hold_deadline = waiting_since + HOLD_TIMEOUT
        else:
            self._take_callback_path(CallbackCause.NO_SUPERVISOR_FREE)

    async def _create_escalation(self, waiting_since: datetime) -> str:
        context = collect_handover_context(self._engine, self._audit, self._session)
        narrative = await self._narrate(context)
        return self._services.escalations.create(
            self._session.call_id, self._session.customer_id, context, narrative, waiting_since
        )

    async def _narrate(self, context: HandoverContext) -> HandoverNarrative:
        try:
            return await self._services.narrate(replace(context, outbound=None))
        except Exception as error:  # noqa: BLE001 - a failed summary must never lose the escalation
            logger.warning(f"Handover narrator failed, using the template: {type(error).__name__}")
            return template_narrative(replace(context, outbound=None))

    def _expire_hold_when_due(self) -> None:
        if self._hold_deadline is not None and self._now() >= self._hold_deadline:
            self._hold_deadline = None
            self._take_callback_path(CallbackCause.TIMED_OUT)

    def _take_callback_path(self, cause: CallbackCause) -> None:
        if self._services.escalations.mark_callback_needed(self._escalation_id, cause):
            self._pending_line = SpeakLine(_callback_line(cause), ends_call=True)

    def _now(self) -> datetime:
        return as_utc(self._clock())
