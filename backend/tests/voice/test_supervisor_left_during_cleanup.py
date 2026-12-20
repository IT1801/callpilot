"""A supervisor whose socket goes away still ends the call, even when stopping their listener is cancelled."""

import asyncio

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.handover_flow import HandoverServices
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.summary import template_narrator
from callpilot.conversation.takeover_flow import TakeoverServices
from callpilot.db import create_db_engine, create_tables
from callpilot.escalation.models import Escalation, EscalationStatus, TakeoverEnd
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.escalation.takeover import Supervisor, TakeoverService
from callpilot.voice.call_line import CallLine
from callpilot.voice.live_call import LiveCall
from tests.support import FakeClock

PRIYA = Supervisor(1, "Priya Nair")


class QuietConnection:
    async def send_audio(self, pcm: bytes) -> None: ...
    async def send_message(self, message: dict) -> None: ...
    async def close(self) -> None: ...


class CancelledListener:
    async def stop(self) -> None:
        raise asyncio.CancelledError


class Bench:
    def __init__(self, tmp_path):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'left.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        clock = FakeClock()
        audit = AuditTrail(self.engine, clock)
        presence = SupervisorPresence(lambda _token: True)
        self._dashboard = presence.dashboard_open(PRIYA.user_id, "token")
        self._dashboard.__enter__()
        self.takeovers = TakeoverService(self.engine, audit, lambda _event: None)
        services = HandoverServices(
            EscalationService(self.engine, audit, lambda _event: None),
            template_narrator,
            presence.has_free_supervisor,
        )
        desk = CallDesk(
            self.engine,
            clock,
            audit,
            lambda _event: None,
            services,
            TakeoverServices(self.takeovers, presence),
        )
        self.call = desk.open_call("cust-aarav")
        self.hang_ups = 0
        self.line = CallLine()
        self.line.hang_up = self._hang_up
        self.live = LiveCall(self.call, self.line, build_supervisor_stt=lambda: None)
        self.connection = QuietConnection()

    async def _hang_up(self) -> None:
        self.hang_ups += 1

    async def supervisor_connected_with_a_listener_that_cannot_stop(self) -> None:
        self.call.session.mark_awaiting_human()
        self.call.handover.start_if_waiting()
        while self.escalation() is None:
            await asyncio.sleep(0.01)
        self.takeovers.accept(self.escalation().id, PRIYA)
        self.call.takeover.begin(PRIYA, self.escalation().id)
        self.line.attach_supervisor(self.connection)
        self.live._listener = CancelledListener()

    def escalation(self) -> Escalation | None:
        with Session(self.engine) as db:
            return db.exec(select(Escalation)).first()


@pytest.fixture
async def bench(tmp_path) -> Bench:
    bench = Bench(tmp_path)
    await bench.supervisor_connected_with_a_listener_that_cannot_stop()
    return bench


async def test_cancellation_while_stopping_the_listener_still_hangs_up_and_records_why(bench):
    with pytest.raises(asyncio.CancelledError):
        await bench.live.supervisor_disconnected(bench.connection)

    assert bench.hang_ups == 1
    assert bench.call.takeover.settle() is TakeoverEnd.SUPERVISOR_LEFT


async def test_the_escalation_is_resolved_once_the_call_settles_after_a_cancelled_cleanup(bench):
    with pytest.raises(asyncio.CancelledError):
        await bench.live.supervisor_disconnected(bench.connection)

    bench.call.takeover.settle()

    assert bench.escalation().status is EscalationStatus.RESOLVED


async def test_the_cancellation_is_not_swallowed(bench):
    with pytest.raises(asyncio.CancelledError):
        await bench.live.supervisor_disconnected(bench.connection)
