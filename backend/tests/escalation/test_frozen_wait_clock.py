"""A caller who has been sent to a callback stops waiting: the wait is frozen at that moment."""

from datetime import timedelta

import pytest
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.dashboard.escalation_queries import find_escalation_detail, list_inbox
from callpilot.escalation.models import (
    CallbackCause,
    Escalation,
    EscalationReason,
    EscalationStatus,
)
from callpilot.escalation.service import EscalationService
from tests.support import FakeClock

ESCALATION_ID = "esc-1"


class Bench:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        self.service = EscalationService(
            engine, AuditTrail(engine, self.clock), lambda _event: None, self.clock
        )
        self.waiting_since = self.clock()
        with Session(engine) as db:
            db.add(
                Escalation(
                    id=ESCALATION_ID,
                    call_id="call-1",
                    customer_id="cust-aarav",
                    reason=EscalationReason.HUMAN_REQUESTED,
                    tier="T0",
                    waiting_since=self.waiting_since,
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                    handover={"verification_timeline": [], "agent_actions": [], "last_turns": []},
                )
            )
            db.commit()

    def stored(self) -> Escalation:
        with Session(self.engine) as db:
            return db.get(Escalation, ESCALATION_ID)

    def card(self):
        with Session(self.engine) as db:
            [card] = list_inbox(db, self.clock())
            return card

    def detail(self):
        with Session(self.engine) as db:
            return find_escalation_detail(db, ESCALATION_ID, self.clock())


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


def test_a_waiting_escalation_has_no_wait_stopped_time(bench):
    assert bench.stored().wait_stopped_at is None
    assert bench.card().wait_stopped_at is None


def test_marking_callback_needed_stamps_the_injected_clock(bench):
    bench.clock.advance(seconds=95)

    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.TIMED_OUT)

    stopped = bench.stored().wait_stopped_at
    assert stopped.replace(tzinfo=None) == bench.clock().replace(tzinfo=None)


def test_the_card_reports_when_the_wait_stopped(bench):
    bench.clock.advance(seconds=95)
    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.TIMED_OUT)

    card = bench.card()

    assert card.status is EscalationStatus.CALLBACK_NEEDED
    assert card.wait_stopped_at == bench.clock()


def test_the_wait_is_the_time_between_starting_to_wait_and_the_stop(bench):
    bench.clock.advance(seconds=95)
    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.NO_SUPERVISOR_FREE)

    assert bench.card().wait_seconds == 95


def test_the_wait_stays_fixed_however_much_time_passes_afterwards(bench):
    bench.clock.advance(seconds=95)
    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.TIMED_OUT)

    bench.clock.advance(hours=3)

    card = bench.card()
    assert card.wait_seconds == 95
    assert card.wait_stopped_at == bench.waiting_since + timedelta(seconds=95)


def test_a_still_waiting_caller_keeps_waiting_as_time_passes(bench):
    bench.clock.advance(seconds=30)
    assert bench.card().wait_seconds == 30

    bench.clock.advance(seconds=30)

    assert bench.card().wait_seconds == 60


def test_the_detail_view_freezes_the_wait_too(bench):
    bench.clock.advance(seconds=40)
    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.CALLER_LEFT)
    bench.clock.advance(minutes=30)

    detail = bench.detail()

    assert detail.wait_seconds == 40
    assert detail.wait_stopped_at == bench.waiting_since + timedelta(seconds=40)


def test_a_second_attempt_does_not_move_the_stop_time(bench):
    bench.clock.advance(seconds=40)
    bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.TIMED_OUT)

    bench.clock.advance(seconds=500)
    changed = bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.CALLER_LEFT)

    assert changed is False
    assert bench.card().wait_seconds == 40


def test_an_escalation_that_is_no_longer_waiting_is_not_stamped(bench):
    with Session(bench.engine) as db:
        escalation = db.get(Escalation, ESCALATION_ID)
        escalation.status = EscalationStatus.TAKEN_OVER
        db.add(escalation)
        db.commit()

    changed = bench.service.mark_callback_needed(ESCALATION_ID, CallbackCause.CALLER_LEFT)

    assert changed is False
    assert bench.stored().wait_stopped_at is None
