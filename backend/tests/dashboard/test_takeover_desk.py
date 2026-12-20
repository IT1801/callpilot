"""What a supervisor's accept, undo or end-call does, with the live call replaced by a stand-in."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.conversation.takeover_flow import UndoOutcome
from callpilot.dashboard.schemas import TakeoverRefusalCode
from callpilot.dashboard.takeover_desk import (
    END_CALL_WAIT_SECONDS,
    Done,
    Refused,
    TakeoverDesk,
    TakeoverStarted,
)
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.takeover import EscalationNotFound, Supervisor, TakeoverService
from tests.support import FakeClock

CALL_ID = "call-1"
ESCALATION_ID = "esc-1"
PRIYA = Supervisor(1, "Priya Nair")
MEERA = Supervisor(2, "Meera Iyer")


@dataclass
class LiveCallStandIn:
    call_id: str = CALL_ID
    needs_recording_reminder: bool = False
    undo_outcome: UndoOutcome = UndoOutcome.UNDONE
    can_end: bool = True
    begun_by: list[Supervisor] = field(default_factory=list)
    waited_seconds: list[float] = field(default_factory=list)

    async def begin_takeover(self, supervisor: Supervisor, escalation_id: str) -> None:
        self.begun_by.append(supervisor)

    async def undo_takeover(self, user_id: int) -> UndoOutcome:
        return self.undo_outcome

    async def end_call(self, user_id: int) -> bool:
        return self.can_end

    async def wait_until_finished(self, timeout_seconds: float) -> bool:
        self.waited_seconds.append(timeout_seconds)
        return True


class Calls:
    def __init__(self, live: LiveCallStandIn | None):
        self.live = live

    def find(self, call_id: str):
        return self.live if self.live and call_id == self.live.call_id else None


class Bench:
    def __init__(self, engine, live: LiveCallStandIn | None):
        self.engine = engine
        self.presence = SupervisorPresence(lambda _token: True)
        self.tickets: list[tuple[str, int]] = []
        self.escalations = TakeoverService(engine, AuditTrail(engine, FakeClock()), lambda _e: None)
        self.desk = TakeoverDesk(self.escalations, self.presence, Calls(live), self._issue_ticket)

    def _issue_ticket(self, call_id: str, user_id: int) -> str:
        self.tickets.append((call_id, user_id))
        return f"ticket-{call_id}-{user_id}"

    def add_escalation(
        self,
        status: EscalationStatus = EscalationStatus.WAITING,
        reason: EscalationReason = EscalationReason.HUMAN_REQUESTED,
    ) -> None:
        with Session(self.engine) as db:
            db.add(
                Escalation(
                    id=ESCALATION_ID,
                    call_id=CALL_ID,
                    customer_id="cust-aarav",
                    reason=reason,
                    status=status,
                    tier="T0",
                    waiting_since=datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                )
            )
            db.commit()

    def status(self) -> EscalationStatus:
        with Session(self.engine) as db:
            return db.get(Escalation, ESCALATION_ID).status


@pytest.fixture
def live() -> LiveCallStandIn:
    return LiveCallStandIn()


@pytest.fixture
def bench(seeded_engine, live) -> Bench:
    bench = Bench(seeded_engine, live)
    bench.add_escalation()
    return bench


# --- accept ---


async def test_accepting_starts_the_takeover_and_returns_a_ticket_for_that_supervisor(bench, live):
    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert outcome == TakeoverStarted("ticket-call-1-1", recording_reminder=False)
    assert bench.tickets == [(CALL_ID, PRIYA.user_id)]
    assert live.begun_by == [PRIYA]
    assert bench.status() is EscalationStatus.TAKEN_OVER


async def test_accepting_passes_on_the_recording_reminder_of_the_call(bench, live):
    live.needs_recording_reminder = True

    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert outcome.recording_reminder is True


async def test_a_supervisor_already_in_a_takeover_is_refused_with_the_reason(bench, live):
    bench.presence.start_takeover(PRIYA.user_id)

    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert isinstance(outcome, Refused)
    assert outcome.code is TakeoverRefusalCode.SUPERVISOR_IN_TAKEOVER
    assert (
        outcome.message == "You are already in a takeover. End that call before accepting another."
    )
    assert bench.status() is EscalationStatus.WAITING
    assert live.begun_by == []


async def test_the_second_supervisor_is_told_who_took_the_call(bench, live):
    await bench.desk.accept(ESCALATION_ID, PRIYA)

    outcome = await bench.desk.accept(ESCALATION_ID, MEERA)

    assert outcome == Refused(
        TakeoverRefusalCode.ALREADY_TAKEN_OVER,
        "Already taken over by Priya Nair",
        taken_over_by="Priya Nair",
    )
    assert live.begun_by == [PRIYA]
    assert bench.tickets == [(CALL_ID, PRIYA.user_id)]


async def test_a_callback_needed_escalation_cannot_be_accepted_because_the_caller_left(
    seeded_engine, live
):
    bench = Bench(seeded_engine, live)
    bench.add_escalation(EscalationStatus.CALLBACK_NEEDED)

    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert outcome == Refused(TakeoverRefusalCode.CALLER_LEFT, "Caller has left the call")
    assert live.begun_by == []
    assert bench.tickets == []


async def test_a_resolved_escalation_is_reported_as_already_resolved(seeded_engine, live):
    bench = Bench(seeded_engine, live)
    bench.add_escalation(EscalationStatus.RESOLVED)

    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert outcome.code is TakeoverRefusalCode.ALREADY_RESOLVED


async def test_accepting_when_the_call_is_no_longer_running_says_the_caller_left(seeded_engine):
    bench = Bench(seeded_engine, live=None)
    bench.add_escalation()

    outcome = await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert outcome == Refused(TakeoverRefusalCode.CALLER_LEFT, "Caller has left the call")
    assert bench.status() is EscalationStatus.WAITING


async def test_accepting_an_unknown_escalation_is_not_found(bench):
    assert await bench.desk.accept("nope", PRIYA) == EscalationNotFound()


# --- undo ---


async def test_undo_inside_the_window_is_done(bench, live):
    await bench.desk.accept(ESCALATION_ID, PRIYA)

    assert await bench.desk.undo(ESCALATION_ID, PRIYA.user_id) == Done()


@pytest.mark.parametrize(
    ("outcome", "code", "message"),
    [
        (
            UndoOutcome.WINDOW_CLOSED,
            TakeoverRefusalCode.UNDO_WINDOW_CLOSED,
            "The undo window has closed.",
        ),
        (
            UndoOutcome.NOT_YOUR_TAKEOVER,
            TakeoverRefusalCode.NOT_YOUR_TAKEOVER,
            "This takeover belongs to another supervisor.",
        ),
    ],
)
async def test_undo_that_the_call_refuses_says_why(bench, live, outcome, code, message):
    live.undo_outcome = outcome

    assert await bench.desk.undo(ESCALATION_ID, PRIYA.user_id) == Refused(code, message)


async def test_undo_after_the_call_has_gone_says_the_caller_left(seeded_engine):
    bench = Bench(seeded_engine, live=None)
    bench.add_escalation()

    outcome = await bench.desk.undo(ESCALATION_ID, PRIYA.user_id)

    assert outcome.code is TakeoverRefusalCode.CALLER_LEFT


async def test_undo_of_an_unknown_escalation_is_not_found(bench):
    assert await bench.desk.undo("nope", PRIYA.user_id) == EscalationNotFound()


# --- end call ---


async def test_ending_the_call_waits_for_the_call_to_finish_before_answering(bench, live):
    assert await bench.desk.end_call(ESCALATION_ID, PRIYA.user_id) == Done()

    assert live.waited_seconds == [END_CALL_WAIT_SECONDS]


async def test_ending_someone_elses_call_is_refused_and_does_not_wait(bench, live):
    live.can_end = False

    outcome = await bench.desk.end_call(ESCALATION_ID, MEERA.user_id)

    assert outcome == Refused(
        TakeoverRefusalCode.NOT_YOUR_TAKEOVER, "This takeover belongs to another supervisor."
    )
    assert live.waited_seconds == []


async def test_ending_a_call_that_has_gone_says_the_caller_left(seeded_engine):
    bench = Bench(seeded_engine, live=None)
    bench.add_escalation()

    outcome = await bench.desk.end_call(ESCALATION_ID, PRIYA.user_id)

    assert outcome.code is TakeoverRefusalCode.CALLER_LEFT
