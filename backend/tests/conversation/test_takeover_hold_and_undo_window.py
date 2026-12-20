"""One call's takeover with an injected clock: the undo window, the connect grace and the hand-back."""

import asyncio
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.conversation import lines
from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.handover_flow import (
    HOLD_TIMEOUT,
    HandoverFlow,
    HandoverServices,
)
from callpilot.conversation.models import Call, Speaker
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import template_narrator
from callpilot.conversation.takeover_flow import (
    SUPERVISOR_CONNECT_GRACE,
    UNDO_WINDOW,
    TakeoverFlow,
    TakeoverServices,
    UndoOutcome,
)
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus, TakeoverEnd
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.escalation.takeover import Supervisor, TakeoverService
from tests.support import FakeClock

CALL_ID = "call-1"
PRIYA = Supervisor(1, "Priya Nair")
MEERA = Supervisor(2, "Meera Iyer")
A_MOMENT = timedelta(milliseconds=1)


class FakeRecorder:
    def __init__(self) -> None:
        self.turns: list[tuple[Speaker, str]] = []
        self.completed = 0

    def record_turn(self, session, speaker, text):
        self.turns.append((speaker, text))

    def mark_completed(self) -> None:
        self.completed += 1


class Bench:
    """A call on hold for a person, with a supervisor dashboard open unless told otherwise."""

    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        audit = AuditTrail(engine, self.clock)
        self.audit = audit
        with Session(engine) as db:
            db.add(Call(id=CALL_ID, customer_id="cust-aarav", started_at=self.clock()))
            db.commit()
        self.session = CallSession(CALL_ID, "cust-aarav", state=CallState.AWAITING_HUMAN)
        self.session.escalation_reason = EscalationReason.HUMAN_REQUESTED
        self.presence = SupervisorPresence(lambda _token: True)
        self._dashboard = self.presence.dashboard_open(PRIYA.user_id, "token")
        self._dashboard.__enter__()
        self.takeovers = TakeoverService(engine, audit, lambda _event: None)
        handover_services = HandoverServices(
            EscalationService(engine, audit, lambda _event: None),
            template_narrator,
            self.presence.has_free_supervisor,
        )
        self.handover = HandoverFlow(
            self.session, engine, audit, self.clock, handover_services, lambda: None
        )
        self.recorder = FakeRecorder()
        self.flow = TakeoverFlow(
            self.session,
            self.recorder,
            self.handover,
            self.clock,
            TakeoverServices(self.takeovers, self.presence),
        )

    def close_dashboard(self) -> None:
        self._dashboard.__exit__(None, None, None)

    async def waiting_for_a_person(self) -> str:
        self.handover.start_if_waiting()
        deadline = asyncio.get_running_loop().time() + 5
        while self.escalation() is None:
            assert asyncio.get_running_loop().time() < deadline, "escalation was never created"
            await asyncio.sleep(0.01)
        return self.escalation().id

    async def accepted_by(self, supervisor: Supervisor = PRIYA) -> str:
        escalation_id = await self.waiting_for_a_person()
        self.takeovers.accept(escalation_id, supervisor)
        self.flow.begin(supervisor, escalation_id)
        return escalation_id

    def escalation(self) -> Escalation | None:
        with Session(self.engine) as db:
            return db.exec(select(Escalation)).first()

    def audit_kinds(self) -> list[str]:
        return [event.kind for event in self.audit.events_for_call(CALL_ID)]


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


# --- beginning a takeover ---


async def test_beginning_a_takeover_hands_the_call_to_the_supervisor(bench):
    await bench.accepted_by(PRIYA)

    assert bench.session.state is CallState.HANDED_OVER
    assert bench.flow.is_active
    assert bench.flow.is_taken_by(PRIYA.user_id)
    assert not bench.flow.is_taken_by(MEERA.user_id)


async def test_a_supervisor_in_a_takeover_is_not_counted_as_free(bench):
    assert bench.presence.has_free_supervisor() is True

    await bench.accepted_by(PRIYA)

    assert bench.presence.has_free_supervisor() is False


async def test_the_two_minute_hold_does_not_end_the_call_once_a_supervisor_has_it(bench):
    escalation_id = await bench.accepted_by()

    bench.clock.advance(seconds=HOLD_TIMEOUT.total_seconds() + 60)

    assert bench.handover.next_action() is None
    assert bench.escalation().status is EscalationStatus.TAKEN_OVER
    assert bench.escalation().id == escalation_id


async def test_a_waiting_line_not_yet_spoken_is_dropped_when_a_supervisor_takes_over(bench):
    await bench.accepted_by()
    bench.flow.undo(PRIYA.user_id)  # queues "still connecting" for the caller
    bench.takeovers.accept(bench.escalation().id, PRIYA)

    bench.flow.begin(PRIYA, bench.escalation().id)

    assert bench.handover.next_action() is None


async def test_only_a_consent_refusal_call_asks_for_the_recording_reminder(seeded_engine):
    bench = Bench(seeded_engine)
    bench.session.escalation_reason = EscalationReason.CONSENT_REFUSED

    assert bench.flow.needs_recording_reminder is True


async def test_a_call_that_agreed_to_recording_needs_no_recording_reminder(bench):
    assert bench.flow.needs_recording_reminder is False


# --- the undo window (8 s) ---


async def test_undo_works_right_at_the_end_of_the_eight_second_window(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=UNDO_WINDOW.total_seconds())

    assert bench.flow.undo(PRIYA.user_id) is UndoOutcome.UNDONE


async def test_undo_is_refused_one_moment_after_the_window_closes(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=UNDO_WINDOW.total_seconds())
    bench.clock.now += A_MOMENT

    assert bench.flow.undo(PRIYA.user_id) is UndoOutcome.WINDOW_CLOSED


async def test_a_refused_late_undo_leaves_the_takeover_running(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=30)

    bench.flow.undo(PRIYA.user_id)

    assert bench.flow.is_active
    assert bench.session.state is CallState.HANDED_OVER
    assert bench.escalation().status is EscalationStatus.TAKEN_OVER


async def test_the_undo_window_is_eight_seconds():
    assert UNDO_WINDOW == timedelta(seconds=8)


async def test_another_supervisor_cannot_undo_the_takeover(bench):
    await bench.accepted_by(PRIYA)

    assert bench.flow.undo(MEERA.user_id) is UndoOutcome.NOT_YOUR_TAKEOVER
    assert bench.flow.is_active


async def test_undo_with_no_takeover_running_is_not_anyones_takeover(bench):
    assert bench.flow.undo(PRIYA.user_id) is UndoOutcome.NOT_YOUR_TAKEOVER


# --- undo hands the caller back to the hold ---


async def test_undo_returns_the_escalation_to_waiting(bench):
    await bench.accepted_by()

    bench.flow.undo(PRIYA.user_id)

    escalation = bench.escalation()
    assert (escalation.status, escalation.taken_over_by_name) == (EscalationStatus.WAITING, None)


async def test_undo_puts_the_call_back_in_the_hold_state_and_frees_the_supervisor(bench):
    await bench.accepted_by()

    bench.flow.undo(PRIYA.user_id)

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert not bench.flow.is_active
    assert bench.presence.has_free_supervisor() is True


async def test_after_undo_the_caller_hears_that_the_bank_is_still_connecting(bench):
    await bench.accepted_by()

    bench.flow.undo(PRIYA.user_id)

    assert bench.handover.next_action() == SpeakLine(lines.STILL_CONNECTING)


async def test_after_undo_the_two_minute_hold_starts_over(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=5)
    bench.flow.undo(PRIYA.user_id)
    bench.handover.next_action()  # the "still connecting" line

    bench.clock.advance(seconds=HOLD_TIMEOUT.total_seconds() - 1)
    assert bench.handover.next_action() is None
    bench.clock.advance(seconds=1)
    assert bench.handover.next_action() == SpeakLine(lines.CALLBACK_PROMISE, ends_call=True)


async def test_undo_with_no_supervisor_free_takes_the_callback_path(seeded_engine):
    bench = Bench(seeded_engine)
    await bench.accepted_by(PRIYA)
    bench.close_dashboard()

    bench.flow.undo(PRIYA.user_id)

    assert bench.escalation().status is EscalationStatus.CALLBACK_NEEDED
    assert bench.handover.next_action() == SpeakLine(lines.CALLBACK_PROMISE, ends_call=True)


async def test_undo_writes_takeover_started_then_undone_to_the_audit_trail(bench):
    await bench.accepted_by()

    bench.flow.undo(PRIYA.user_id)

    assert [k for k in bench.audit_kinds() if k.startswith("takeover.")] == [
        "takeover.started",
        "takeover.undone",
    ]


# --- the 10 s connect grace ---


async def test_a_supervisor_who_never_connects_is_released_after_ten_seconds(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=SUPERVISOR_CONNECT_GRACE.total_seconds())

    assert bench.flow.release_if_supervisor_never_connected() is True

    assert bench.escalation().status is EscalationStatus.WAITING
    assert bench.session.state is CallState.AWAITING_HUMAN


async def test_a_supervisor_is_not_released_just_before_the_grace_runs_out(bench):
    await bench.accepted_by()
    bench.clock.advance(seconds=SUPERVISOR_CONNECT_GRACE.total_seconds())
    bench.clock.now -= A_MOMENT

    assert bench.flow.release_if_supervisor_never_connected() is False
    assert bench.flow.is_active


async def test_a_connected_supervisor_is_never_released_by_the_grace(bench):
    await bench.accepted_by()
    bench.flow.mark_supervisor_connected()
    bench.clock.advance(minutes=5)

    assert bench.flow.release_if_supervisor_never_connected() is False
    assert bench.flow.is_active


async def test_the_grace_does_nothing_when_there_is_no_takeover(bench):
    assert bench.flow.release_if_supervisor_never_connected() is False


# --- the call is over ---


async def test_settling_a_supervisor_ended_call_resolves_it_and_frees_the_supervisor(bench):
    escalation_id = await bench.accepted_by()
    bench.flow.note_ended_by(TakeoverEnd.SUPERVISOR_ENDED)

    cause = bench.flow.settle()

    assert cause is TakeoverEnd.SUPERVISOR_ENDED
    assert bench.escalation().status is EscalationStatus.RESOLVED
    assert bench.presence.has_free_supervisor() is True
    assert bench.recorder.completed == 1
    assert bench.flow.last_end is TakeoverEnd.SUPERVISOR_ENDED
    assert bench.escalation().id == escalation_id


async def test_a_call_that_ends_with_no_recorded_reason_counts_as_the_caller_hanging_up(bench):
    await bench.accepted_by()

    assert bench.flow.settle() is TakeoverEnd.CALLER_DISCONNECTED


async def test_the_first_recorded_reason_for_ending_wins(bench):
    await bench.accepted_by()
    bench.flow.note_ended_by(TakeoverEnd.SUPERVISOR_ENDED)
    bench.flow.note_ended_by(TakeoverEnd.SUPERVISOR_LEFT)

    assert bench.flow.settle() is TakeoverEnd.SUPERVISOR_ENDED


async def test_settling_audits_the_cause_the_call_ended_with(bench):
    await bench.accepted_by()
    bench.flow.note_ended_by(TakeoverEnd.SUPERVISOR_LEFT)

    bench.flow.settle()

    assert [k for k in bench.audit_kinds() if k.startswith("takeover.")] == [
        "takeover.started",
        "takeover.ended",
    ]


async def test_settling_a_call_nobody_took_over_resolves_nothing(bench):
    await bench.waiting_for_a_person()

    assert bench.flow.settle() is None
    assert bench.escalation().status is EscalationStatus.WAITING
    assert bench.recorder.completed == 0


async def test_settling_after_an_undo_does_not_resolve_the_escalation(bench):
    await bench.accepted_by()
    bench.flow.undo(PRIYA.user_id)

    assert bench.flow.settle() is None
    assert bench.escalation().status is EscalationStatus.WAITING


async def test_supervisor_turns_are_recorded_under_the_supervisor_speaker(bench):
    await bench.accepted_by()

    bench.flow.record_supervisor_turn("Hello, this is Priya.")

    assert bench.recorder.turns == [(Speaker.SUPERVISOR, "Hello, this is Priya.")]
