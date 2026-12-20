"""One supervisor cannot end up in two takeovers by accepting two calls at the same moment."""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.dashboard.schemas import TakeoverRefusalCode
from callpilot.dashboard.takeover_desk import Refused, TakeoverDesk, TakeoverStarted
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.takeover import Supervisor, TakeoverService
from tests.support import FakeClock

PRIYA = Supervisor(1, "Priya Nair")
MEERA = Supervisor(2, "Meera Iyer")


@dataclass
class SlowLiveCall:
    """A live call whose takeover takes a moment to register, as real audio set-up does."""

    call_id: str
    presence: SupervisorPresence
    begun_by: list[int] = field(default_factory=list)
    needs_recording_reminder: bool = False

    async def begin_takeover(self, supervisor: Supervisor, escalation_id: str) -> None:
        await asyncio.sleep(0.01)
        self.begun_by.append(supervisor.user_id)
        self.presence.start_takeover(supervisor.user_id)


class Calls:
    def __init__(self, calls: list[SlowLiveCall]):
        self._by_id = {call.call_id: call for call in calls}

    def find(self, call_id: str):
        return self._by_id.get(call_id)


class Bench:
    def __init__(self, engine, escalation_count: int = 2):
        self.engine = engine
        self.presence = SupervisorPresence(lambda _token: True)
        self.live = [
            SlowLiveCall(f"call-{n}", self.presence) for n in range(1, escalation_count + 1)
        ]
        service = TakeoverService(engine, AuditTrail(engine, FakeClock()), lambda _e: None)
        self.desk = TakeoverDesk(
            service, self.presence, Calls(self.live), lambda call_id, user_id: "ticket"
        )
        for number in range(1, escalation_count + 1):
            self._add_escalation(number)

    def _add_escalation(self, number: int) -> None:
        with Session(self.engine) as db:
            db.add(
                Escalation(
                    id=f"esc-{number}",
                    call_id=f"call-{number}",
                    customer_id="cust-aarav",
                    reason=EscalationReason.HUMAN_REQUESTED,
                    status=EscalationStatus.WAITING,
                    tier="T0",
                    waiting_since=datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                )
            )
            db.commit()

    def status_of(self, number: int) -> EscalationStatus:
        with Session(self.engine) as db:
            return db.get(Escalation, f"esc-{number}").status

    def taken_over_count(self) -> int:
        with Session(self.engine) as db:
            rows = db.exec(
                select(Escalation).where(Escalation.status == EscalationStatus.TAKEN_OVER)
            )
            return len(list(rows))


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


async def test_two_concurrent_accepts_by_one_supervisor_start_exactly_one_takeover(bench):
    outcomes = await asyncio.gather(
        bench.desk.accept("esc-1", PRIYA), bench.desk.accept("esc-2", PRIYA)
    )

    assert sum(isinstance(outcome, TakeoverStarted) for outcome in outcomes) == 1
    assert bench.taken_over_count() == 1
    assert sum(len(call.begun_by) for call in bench.live) == 1


async def test_the_accept_that_loses_is_told_the_supervisor_is_already_in_a_takeover(bench):
    outcomes = await asyncio.gather(
        bench.desk.accept("esc-1", PRIYA), bench.desk.accept("esc-2", PRIYA)
    )

    [refusal] = [outcome for outcome in outcomes if isinstance(outcome, Refused)]
    assert refusal.code is TakeoverRefusalCode.SUPERVISOR_IN_TAKEOVER


async def test_the_escalation_that_lost_stays_waiting_for_someone_else(bench):
    outcomes = await asyncio.gather(
        bench.desk.accept("esc-1", PRIYA), bench.desk.accept("esc-2", PRIYA)
    )

    lost = 2 if isinstance(outcomes[0], TakeoverStarted) else 1
    assert bench.status_of(lost) is EscalationStatus.WAITING


async def test_many_concurrent_accepts_by_one_supervisor_still_start_only_one(seeded_engine):
    bench = Bench(seeded_engine, escalation_count=6)

    outcomes = await asyncio.gather(*(bench.desk.accept(f"esc-{n}", PRIYA) for n in range(1, 7)))

    assert sum(isinstance(outcome, TakeoverStarted) for outcome in outcomes) == 1
    assert bench.taken_over_count() == 1


async def test_two_different_supervisors_can_each_take_over_a_call_at_the_same_time(bench):
    outcomes = await asyncio.gather(
        bench.desk.accept("esc-1", PRIYA), bench.desk.accept("esc-2", MEERA)
    )

    assert all(isinstance(outcome, TakeoverStarted) for outcome in outcomes)
    assert bench.taken_over_count() == 2


async def test_one_supervisors_slow_accept_does_not_hold_up_another_supervisor(bench):
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    original = bench.live[0].begin_takeover

    async def stalled(supervisor, escalation_id):
        first_started.set()
        await release_first.wait()
        await original(supervisor, escalation_id)

    bench.live[0].begin_takeover = stalled
    priya = asyncio.create_task(bench.desk.accept("esc-1", PRIYA))
    await first_started.wait()

    meera = await asyncio.wait_for(bench.desk.accept("esc-2", MEERA), 1)

    assert isinstance(meera, TakeoverStarted)
    release_first.set()
    assert isinstance(await priya, TakeoverStarted)


async def test_a_supervisor_can_accept_again_once_the_first_takeover_has_ended(bench):
    first = await bench.desk.accept("esc-1", PRIYA)
    bench.presence.end_takeover(PRIYA.user_id)

    second = await bench.desk.accept("esc-2", PRIYA)

    assert isinstance(first, TakeoverStarted) and isinstance(second, TakeoverStarted)
