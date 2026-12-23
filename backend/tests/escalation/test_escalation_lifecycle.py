import asyncio

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.conversation import lines
from callpilot.conversation.handover_flow import HandoverFlow, HandoverServices
from callpilot.conversation.models import Call
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import template_narrator
from callpilot.escalation.models import (
    CallbackCause,
    Escalation,
    EscalationReason,
    EscalationStatus,
)
from callpilot.escalation.service import EscalationService
from tests.support import FakeClock

CALL_ID = "call-1"


class Bench:
    """A call that is waiting for a person, with every collaborator observable."""

    def __init__(self, engine, has_free_supervisor: bool, reason=EscalationReason.HUMAN_REQUESTED):
        self.engine = engine
        self.clock = FakeClock()
        self.audit = AuditTrail(engine, self.clock)
        self.published: list[dict] = []
        self.free = has_free_supervisor
        self.abandon_calls = 0
        with Session(engine) as db:
            db.add(Call(id=CALL_ID, customer_id="cust-aarav", started_at=self.clock()))
            db.commit()
        self.session = CallSession(CALL_ID, "cust-aarav", state=CallState.AWAITING_HUMAN)
        self.session.escalation_reason = reason
        self.service = EscalationService(engine, self.audit, self.published.append)
        services = HandoverServices(self.service, template_narrator, lambda: self.free)
        self.flow = HandoverFlow(
            self.session, engine, self.audit, self.clock, services, self._abandon
        )

    def _abandon(self) -> None:
        self.abandon_calls += 1

    async def start_and_wait_for_escalation(self) -> Escalation:
        self.flow.start_if_waiting()
        deadline = asyncio.get_running_loop().time() + 5
        while self.escalation() is None:
            assert asyncio.get_running_loop().time() < deadline, "escalation was never created"
            await asyncio.sleep(0.01)
        return self.escalation()

    def escalation(self) -> Escalation | None:
        with Session(self.engine) as db:
            return db.exec(select(Escalation)).first()

    def audit_events(self, kind: str) -> list[AuditEvent]:
        return [e for e in self.audit.events_for_call(CALL_ID) if e.kind == kind]


@pytest.fixture
def waiting_with_free_supervisor(seeded_engine) -> Bench:
    return Bench(seeded_engine, has_free_supervisor=True)


@pytest.fixture
def waiting_with_nobody_free(seeded_engine) -> Bench:
    return Bench(seeded_engine, has_free_supervisor=False)


# --- creating the escalation ---


@pytest.mark.parametrize("reason", list(EscalationReason))
async def test_every_reason_creates_a_waiting_escalation_for_the_call(seeded_engine, reason):
    bench = Bench(seeded_engine, has_free_supervisor=True, reason=reason)

    escalation = await bench.start_and_wait_for_escalation()

    assert (escalation.call_id, escalation.customer_id, escalation.reason, escalation.status) == (
        CALL_ID,
        "cust-aarav",
        reason,
        EscalationStatus.WAITING,
    )


async def test_the_escalation_records_when_the_caller_started_waiting(waiting_with_free_supervisor):
    bench = waiting_with_free_supervisor
    bench.clock.advance(seconds=42)

    escalation = await bench.start_and_wait_for_escalation()

    assert escalation.waiting_since.replace(tzinfo=None) == bench.clock().replace(tzinfo=None)


async def test_creating_an_escalation_writes_the_reason_to_the_audit_trail(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor

    escalation = await bench.start_and_wait_for_escalation()

    [event] = bench.audit_events("escalation.created")
    assert event.details == {
        "escalation_id": escalation.id,
        "reason": "human_requested",
        "reason_text": escalation.reason_text,
        "is_urgent": "false",
    }


async def test_creating_an_escalation_publishes_it_for_the_inbox_with_the_customer_name(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor

    escalation = await bench.start_and_wait_for_escalation()

    assert bench.published == [
        {
            "type": "escalation.created",
            "escalationId": escalation.id,
            "callId": CALL_ID,
            "customerName": "Aarav Mehta",
            "isUrgent": False,
        }
    ]


async def test_starting_twice_creates_only_one_escalation(waiting_with_free_supervisor):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()

    bench.flow.start_if_waiting()
    await asyncio.sleep(0.1)

    with Session(bench.engine) as db:
        assert len(db.exec(select(Escalation)).all()) == 1


@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.T1_VERIFIED, CallState.CONSENT])
async def test_a_call_that_is_not_waiting_for_a_person_creates_no_escalation(seeded_engine, state):
    bench = Bench(seeded_engine, has_free_supervisor=True)
    bench.session.state = state

    bench.flow.start_if_waiting()
    await asyncio.sleep(0.1)

    assert bench.escalation() is None


# --- nobody free: callback straight away ---


async def test_with_no_free_supervisor_the_agent_promises_a_callback_and_ends_the_call(
    waiting_with_nobody_free,
):
    bench = waiting_with_nobody_free
    await bench.start_and_wait_for_escalation()

    action = bench.flow.next_action()

    assert (action.text, action.ends_call, action.abandons_call) == (
        lines.CALLBACK_PROMISE,
        True,
        False,
    )


async def test_with_no_free_supervisor_the_escalation_is_marked_callback_needed(
    waiting_with_nobody_free,
):
    bench = waiting_with_nobody_free

    escalation = await bench.start_and_wait_for_escalation()

    assert escalation.status is EscalationStatus.CALLBACK_NEEDED


async def test_with_no_free_supervisor_the_audit_trail_records_the_cause(waiting_with_nobody_free):
    bench = waiting_with_nobody_free

    escalation = await bench.start_and_wait_for_escalation()

    [event] = bench.audit_events("escalation.callback_needed")
    assert event.details == {"escalation_id": escalation.id, "cause": "no_supervisor_free"}


async def test_with_no_free_supervisor_the_inbox_is_told_the_escalation_needs_a_callback(
    waiting_with_nobody_free,
):
    bench = waiting_with_nobody_free

    escalation = await bench.start_and_wait_for_escalation()

    assert bench.published[-1] == {
        "type": "escalation.updated",
        "escalationId": escalation.id,
        "callId": CALL_ID,
        "status": "callback_needed",
    }


async def test_the_callback_promise_is_given_only_once(waiting_with_nobody_free):
    bench = waiting_with_nobody_free
    await bench.start_and_wait_for_escalation()
    bench.flow.next_action()

    assert bench.flow.next_action() is None


def test_the_callback_promise_wording_promises_a_callback_and_says_goodbye():
    assert "call you back" in lines.CALLBACK_PROMISE
    assert lines.CALLBACK_PROMISE.endswith("Goodbye.")


# --- free supervisors but nobody accepts ---


async def test_while_a_supervisor_is_free_the_caller_is_left_waiting(waiting_with_free_supervisor):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()

    assert bench.flow.next_action() is None
    assert bench.escalation().status is EscalationStatus.WAITING
    assert bench.audit_events("escalation.callback_needed") == []
    assert escalation.status is EscalationStatus.WAITING


async def test_one_second_before_two_minutes_the_escalation_is_still_waiting(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()

    bench.clock.advance(minutes=1, seconds=59, milliseconds=999)

    assert bench.flow.next_action() is None
    assert bench.escalation().status is EscalationStatus.WAITING


async def test_at_exactly_two_minutes_the_escalation_times_out_to_a_callback(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()

    bench.clock.advance(minutes=2)
    action = bench.flow.next_action()

    assert (action.text, action.ends_call) == (lines.CALLBACK_PROMISE, True)
    assert bench.escalation().status is EscalationStatus.CALLBACK_NEEDED


async def test_the_two_minutes_are_counted_from_when_the_caller_started_waiting(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    bench.clock.advance(minutes=3)
    await bench.start_and_wait_for_escalation()

    bench.clock.advance(minutes=1, seconds=59)
    assert bench.flow.next_action() is None

    bench.clock.advance(seconds=1)
    assert bench.flow.next_action().text == lines.CALLBACK_PROMISE


async def test_a_timeout_writes_the_timed_out_cause_to_the_audit_trail(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()

    bench.clock.advance(minutes=2)
    bench.flow.next_action()

    [event] = bench.audit_events("escalation.callback_needed")
    assert event.details == {"escalation_id": escalation.id, "cause": "timed_out"}


async def test_a_timeout_is_handled_once_even_if_checked_again(waiting_with_free_supervisor):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()
    bench.clock.advance(minutes=2)
    bench.flow.next_action()

    bench.clock.advance(minutes=5)

    assert bench.flow.next_action() is None
    assert len(bench.audit_events("escalation.callback_needed")) == 1


async def test_an_escalation_someone_else_already_took_is_not_sent_to_callback_on_timeout(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()
    with Session(bench.engine) as db:
        stored = db.get(Escalation, escalation.id)
        stored.status = EscalationStatus.TAKEN_OVER
        db.add(stored)
        db.commit()

    bench.clock.advance(minutes=3)

    assert bench.flow.next_action() is None
    assert bench.escalation().status is EscalationStatus.TAKEN_OVER
    assert bench.audit_events("escalation.callback_needed") == []


# --- the caller leaves while waiting ---


async def test_a_caller_who_hangs_up_while_waiting_leaves_a_callback_needed_escalation(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()

    await bench.flow.settle()

    assert bench.escalation().status is EscalationStatus.CALLBACK_NEEDED


async def test_a_caller_who_hangs_up_while_waiting_has_the_call_abandoned(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    await bench.start_and_wait_for_escalation()

    await bench.flow.settle()

    assert bench.abandon_calls == 1


async def test_a_caller_who_hangs_up_while_waiting_is_audited_with_the_caller_left_cause(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()

    await bench.flow.settle()

    [event] = bench.audit_events("escalation.callback_needed")
    assert event.details == {"escalation_id": escalation.id, "cause": "caller_left"}


async def test_hanging_up_before_the_summary_is_ready_still_leaves_the_escalation(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    bench.flow.start_if_waiting()

    await bench.flow.settle()

    assert bench.escalation().status is EscalationStatus.CALLBACK_NEEDED
    assert bench.abandon_calls == 1


async def test_a_call_the_agent_ended_after_promising_a_callback_is_not_abandoned(
    waiting_with_nobody_free,
):
    bench = waiting_with_nobody_free
    await bench.start_and_wait_for_escalation()
    bench.flow.next_action()
    bench.flow.note_agent_ended_call()

    await bench.flow.settle()

    assert bench.abandon_calls == 0
    assert len(bench.audit_events("escalation.callback_needed")) == 1


async def test_a_caller_who_hangs_up_after_a_supervisor_took_the_escalation_changes_nothing(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()
    with Session(bench.engine) as db:
        stored = db.get(Escalation, escalation.id)
        stored.status = EscalationStatus.TAKEN_OVER
        db.add(stored)
        db.commit()

    await bench.flow.settle()

    assert bench.escalation().status is EscalationStatus.TAKEN_OVER
    assert bench.abandon_calls == 0


async def test_a_call_that_never_escalated_settles_without_creating_anything(seeded_engine):
    bench = Bench(seeded_engine, has_free_supervisor=True)
    bench.session.state = CallState.T1_VERIFIED

    await bench.flow.settle()

    assert bench.escalation() is None
    assert bench.abandon_calls == 0


# --- the service on its own ---


async def test_moving_an_escalation_that_is_no_longer_waiting_reports_no_change(
    waiting_with_free_supervisor,
):
    bench = waiting_with_free_supervisor
    escalation = await bench.start_and_wait_for_escalation()
    assert bench.service.mark_callback_needed(escalation.id, CallbackCause.TIMED_OUT) is True
    published_before = len(bench.published)

    assert bench.service.mark_callback_needed(escalation.id, CallbackCause.CALLER_LEFT) is False
    assert len(bench.published) == published_before
