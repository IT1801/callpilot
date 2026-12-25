"""serve_call accepts the socket, registers the live call while it runs, and always finishes it."""

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.models import Call
from callpilot.conversation.recorder import CallDesk
from callpilot.db import create_db_engine, create_tables
from callpilot.telephony import call_socket
from callpilot.telephony.call_socket import serve_call
from callpilot.telephony.live_calls import LiveCalls
from tests.support import FakeClock


class FakeWebSocket:
    def __init__(self, accept_error: Exception | None = None) -> None:
        self.accepted = False
        self._accept_error = accept_error

    async def accept(self) -> None:
        if self._accept_error is not None:
            raise self._accept_error
        self.accepted = True


class Bench:
    def __init__(self, tmp_path, monkeypatch):
        engine = create_db_engine(f"sqlite:///{tmp_path / 'serve.db'}")
        create_tables(engine)
        seed_customers(engine)
        clock = FakeClock()
        desk = CallDesk(engine, clock, AuditTrail(engine, clock), lambda _event: None)
        self.call = desk.open_call("cust-aarav")
        self.websocket = FakeWebSocket()
        self.live_calls = LiveCalls()
        self.live_during_run = None
        self.accepted_during_run = None
        self.services_built = 0
        monkeypatch.setattr(call_socket, "FastAPIWebsocketTransport", lambda *a, **k: "transport")

    def run_call_that(self, monkeypatch, outcome: Exception | None = None) -> None:
        async def fake_run_call(transport, call, services, clock_ns, line):
            self.live_during_run = self.live_calls.find(call.session.call_id)
            self.accepted_during_run = self.websocket.accepted
            if outcome is not None:
                raise outcome

        monkeypatch.setattr(call_socket, "run_call", fake_run_call)

    def build_services(self):
        self.services_built += 1
        return "services"

    async def serve(self) -> None:
        await serve_call(
            self.websocket,
            lambda: self.call,
            self.build_services,
            self.live_calls,
            lambda: None,
            lambda: 0,
        )


@pytest.fixture
def bench(tmp_path, monkeypatch) -> Bench:
    return Bench(tmp_path, monkeypatch)


async def test_the_socket_is_accepted_before_the_call_runs(bench, monkeypatch):
    bench.run_call_that(monkeypatch)

    await bench.serve()

    assert bench.accepted_during_run is True


async def test_the_live_call_is_registered_by_call_id_while_the_call_runs(bench, monkeypatch):
    bench.run_call_that(monkeypatch)

    await bench.serve()

    assert bench.live_during_run is not None
    assert bench.live_during_run.call is bench.call


async def test_the_live_call_is_unregistered_once_the_call_is_over(bench, monkeypatch):
    bench.run_call_that(monkeypatch)

    await bench.serve()

    assert bench.live_calls.find(bench.call.session.call_id) is None


async def test_the_live_call_is_finished_after_a_normal_call(bench, monkeypatch):
    bench.run_call_that(monkeypatch)

    await bench.serve()

    assert await bench.live_during_run.wait_until_finished(0.05) is True


async def test_the_live_call_is_finished_and_unregistered_when_the_call_raises(bench, monkeypatch):
    bench.run_call_that(monkeypatch, outcome=RuntimeError("provider failed"))

    with pytest.raises(RuntimeError, match="provider failed"):
        await bench.serve()

    assert await bench.live_during_run.wait_until_finished(0.05) is True
    assert bench.live_calls.find(bench.call.session.call_id) is None


async def test_services_are_built_once_for_the_call(bench, monkeypatch):
    bench.run_call_that(monkeypatch)

    await bench.serve()

    assert bench.services_built == 1


async def test_when_accept_fails_no_call_is_opened(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'accept.db'}")
    create_tables(engine)
    seed_customers(engine)
    clock = FakeClock()
    desk = CallDesk(engine, clock, AuditTrail(engine, clock), lambda _event: None)
    opened: list[str] = []

    def open_call():
        opened.append("cust-aarav")
        return desk.open_call("cust-aarav")

    websocket = FakeWebSocket(accept_error=RuntimeError("browser dropped"))
    with pytest.raises(RuntimeError, match="browser dropped"):
        await serve_call(websocket, open_call, lambda: None, LiveCalls(), lambda: None, lambda: 0)

    assert opened == []
    with Session(engine) as db:
        assert db.exec(select(Call)).all() == []
