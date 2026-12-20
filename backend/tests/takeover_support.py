"""Drivers for supervisor takeover tests: signed-in supervisors and their audio WebSocket."""

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import httpx
from sqlmodel import Session, select
from starlette.testclient import WebSocketTestSession

from callpilot.audit.trail import AuditEvent
from callpilot.conversation.models import Call, Turn
from callpilot.escalation.models import Escalation
from tests.support import DEFAULT_ORIGIN, WAIT_SECONDS

PRIYA = "priya.nair@novabank.example"
MEERA = "meera.iyer@novabank.example"


@dataclass
class Supervisor:
    """A signed-in supervisor. Requests carry their own cookie so two can act on one client."""

    demo_app: object
    email: str
    user_id: int
    name: str
    session_token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"cookie": f"callpilot_session={self.session_token}"}

    @contextmanager
    def dashboard_open(self) -> Iterator[None]:
        presence = self.demo_app.client.app.state.presence
        with presence.dashboard_open(self.user_id, self.session_token):
            yield

    def accept(self, escalation_id: str) -> httpx.Response:
        return self._post(escalation_id, "accept")

    def undo(self, escalation_id: str) -> httpx.Response:
        return self._post(escalation_id, "undo")

    def end_call(self, escalation_id: str) -> httpx.Response:
        return self._post(escalation_id, "end-call")

    def _post(self, escalation_id: str, action: str) -> httpx.Response:
        return self.demo_app.client.post(
            f"/api/escalations/{escalation_id}/{action}", headers=self.headers
        )


def sign_in_supervisor(demo_app, email: str = PRIYA) -> Supervisor:
    client = demo_app.client
    client.cookies.clear()
    demo_app.sign_in(email)
    token = client.cookies.get("callpilot_session")
    client.cookies.clear()
    me = client.get("/api/auth/me", headers={"cookie": f"callpilot_session={token}"}).json()
    return Supervisor(demo_app, email, me["id"], me["name"], token)


@dataclass
class SupervisorSocket:
    """The supervisor's audio socket as the browser drives it."""

    ws: WebSocketTestSession
    messages: list[dict] = field(default_factory=list)
    audio: list[bytes] = field(default_factory=list)

    def send_audio(self, chunk: bytes) -> None:
        self.ws.send_bytes(chunk)

    def say(self, text: str) -> None:
        self.ws.send_json({"type": "fake_utterance", "text": text})

    def drop(self) -> None:
        """The browser's socket goes away. Unlike leaving the `with` block, the test client does
        not cancel the server's handler, so the server cleans up the way it does in production."""
        self.ws.close()

    def wait_for_message(self, kind: str) -> dict:
        self._read_until(lambda: self._has(kind), f"a '{kind}' message")
        return next(m for m in self.messages if m["type"] == kind)

    def wait_for_audio(self, count: int = 1) -> list[bytes]:
        self._read_until(lambda: len(self.audio) >= count, f"{count} audio chunks")
        return self.audio

    def read_until_closed(self) -> int:
        """Reads until the server closes the socket and returns the close code."""
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            frame = self.ws.receive()
            if frame["type"] == "websocket.close":
                return frame.get("code", 1000)
            self._remember(frame)
        raise AssertionError(f"Server never closed the supervisor socket; got {self.messages}")

    def _has(self, kind: str) -> bool:
        return any(m["type"] == kind for m in self.messages)

    def _read_until(self, done: Callable[[], bool], what: str) -> None:
        deadline = time.monotonic() + WAIT_SECONDS
        while not done():
            if time.monotonic() > deadline:
                raise AssertionError(f"Timed out waiting for {what}; got {self.messages}")
            self._remember(self.ws.receive())

    def _remember(self, frame: dict) -> None:
        if frame.get("bytes") is not None:
            self.audio.append(frame["bytes"])
        elif frame.get("text") is not None:
            self.messages.append(json.loads(frame["text"]))


def supervisor_url(ticket: str) -> str:
    return f"/ws/supervisor-call?ticket={ticket}"


@contextmanager
def supervisor_socket(
    demo_app, ticket: str, origin: str = DEFAULT_ORIGIN
) -> Iterator[SupervisorSocket]:
    with demo_app.client.websocket_connect(
        supervisor_url(ticket), headers={"origin": origin}
    ) as ws:
        yield SupervisorSocket(ws)


def the_escalation(demo_app) -> Escalation | None:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first()


def all_escalation_ids(demo_app) -> list[str]:
    """Escalation ids, oldest first."""
    with Session(demo_app.engine) as db:
        return [
            e.id
            for e in db.exec(select(Escalation).order_by(Escalation.waiting_since, Escalation.id))
        ]


def escalation_by_id(demo_app, escalation_id: str) -> Escalation:
    with Session(demo_app.engine) as db:
        return db.get(Escalation, escalation_id)


def the_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def turns_of(demo_app) -> list[Turn]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(Turn).order_by(Turn.id)))


def audit_rows(demo_app, kind: str) -> list[AuditEvent]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == kind)))


def wait_for_server_to_hang_up(call) -> int:
    """Reads the caller's socket until the server closes it, and returns the close code."""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        frame = call.ws.receive()
        if frame["type"] == "websocket.close":
            return frame.get("code", 1000)
    raise AssertionError("The server never hung up on the caller")
