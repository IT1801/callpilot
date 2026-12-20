"""Shared test doubles and a driver for the demo call WebSocket."""

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from loguru import logger
from starlette.testclient import WebSocketTestSession

from callpilot.voice.fakes import FakeSTTService

START_OF_DAY_UTC = datetime(2026, 3, 2, 10, 0, 0, tzinfo=UTC)
DEFAULT_ORIGIN = "http://localhost:3000"
WAIT_SECONDS = 5.0
QUIET_PERIOD_SECONDS = 0.4


class FakeClock:
    def __init__(self, start: datetime = START_OF_DAY_UTC):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class RecordingSTT(FakeSTTService):
    """Fake STT that remembers every audio chunk and utterance that reached it."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.audio_chunks: list[bytes] = []
        self.utterances: list[str] = []

    async def run_stt(self, audio: bytes):
        self.audio_chunks.append(audio)
        yield None

    async def _speak(self, text: str) -> None:
        self.utterances.append(text)
        await super()._speak(text)


def wait_until(condition: Callable[[], bool], what: str, timeout: float = WAIT_SECONDS) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"Timed out waiting for {what}")
        time.sleep(0.02)


def capture_logs(level: str = "DEBUG") -> list[str]:
    """Collects every message logged from now on; call it after the app is built, which resets logging."""
    messages: list[str] = []
    logger.add(lambda message: messages.append(message.record["message"]), level=level)
    return messages


def let_pipeline_settle() -> None:
    time.sleep(QUIET_PERIOD_SECONDS)


@dataclass
class CallSocket:
    """Drives one demo call the way the browser does."""

    ws: WebSocketTestSession
    transcript: list[dict] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)
    audio_chunks: int = 0

    def say(self, text: str) -> None:
        self.ws.send_json({"type": "fake_utterance", "text": text})

    def send(self, message: dict) -> None:
        self.ws.send_json(message)

    def send_audio(self, chunk: bytes = bytes(640)) -> None:
        self.ws.send_bytes(chunk)

    def wait_for_transcript(self, count: int) -> list[dict]:
        self._read_until(lambda: len(self.transcript) >= count, f"{count} transcript lines")
        return self.transcript

    def wait_for_message(self, kind: str) -> dict:
        self._read_until(lambda: self._has(kind), f"a '{kind}' message")
        return next(m for m in reversed(self.messages) if m["type"] == kind)

    def wait_for_audio(self) -> None:
        self._read_until(lambda: self.audio_chunks > 0, "agent audio")

    def wait_for_pong(self, ping_id: int) -> None:
        self.send({"type": "ping", "id": ping_id})
        self._read_until(
            lambda: any(m["type"] == "pong" and m["id"] == ping_id for m in self.messages),
            f"pong {ping_id}",
        )

    def spoken_texts(self, speaker: str) -> list[str]:
        return [line["text"] for line in self.transcript if line["speaker"] == speaker]

    def _has(self, kind: str) -> bool:
        return any(m["type"] == kind for m in self.messages)

    def _read_until(self, done: Callable[[], bool], what: str) -> None:
        deadline = time.monotonic() + WAIT_SECONDS
        while not done():
            if time.monotonic() > deadline:
                raise AssertionError(f"Timed out waiting for {what}; got {self.messages}")
            self._receive_one()

    def _receive_one(self) -> None:
        frame = self.ws.receive()
        if frame.get("bytes") is not None:
            self.audio_chunks += 1
            return
        message = json.loads(frame["text"])
        self.messages.append(message)
        if message["type"] == "transcript":
            self.transcript.append(message)


def request_ticket(client: TestClient, customer_id: str = "cust-aarav") -> str:
    response = client.post("/api/demo/tickets", json={"customerId": customer_id})
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


@contextmanager
def demo_call(demo_app, customer_id: str = "cust-aarav") -> Iterator[CallSocket]:
    """Open a demo call as the browser would, once the agent's opening line has arrived."""
    ticket = request_ticket(demo_app.client, customer_id)
    url = f"/ws/demo-call?ticket={ticket}"
    with demo_app.client.websocket_connect(url, headers={"origin": DEFAULT_ORIGIN}) as ws:
        call = CallSocket(ws)
        call.wait_for_transcript(1)
        yield call


AARAV_DATE_OF_BIRTH = "1988-04-12"
AARAV_LAST_FOUR = "4821"
DIYA_DATE_OF_BIRTH = "1991-09-23"
DIYA_LAST_FOUR = "7364"


class ToolBench:
    """A call session plus the tool environment, driven without the voice pipeline."""

    def __init__(self, engine, customer_id: str = "cust-aarav"):
        from callpilot.conversation.session import CallSession
        from callpilot.conversation.states import CallState
        from callpilot.conversation.tool_types import ToolEnvironment

        self.verification_results = []
        self.masked_values = []
        self.environment = ToolEnvironment(
            engine,
            self.verification_results.append,
            lambda date_of_birth, last_four: self.masked_values.append((date_of_birth, last_four)),
        )
        self.session = CallSession("call-1", customer_id, state=CallState.T0_OPEN)

    def run(self, name: str, **arguments):
        from callpilot.conversation.tool_runner import run_tool

        return run_tool(self.environment, self.session, name, arguments)

    def verify(self, date_of_birth: str, last_four: str):
        return self.run(
            "collect_verification", date_of_birth=date_of_birth, account_last_four=last_four
        )


def verified_bench(engine, customer_id: str, date_of_birth: str, last_four: str) -> ToolBench:
    bench = ToolBench(engine, customer_id)
    outcome = bench.verify(date_of_birth, last_four)
    assert outcome.result["status"] == "verified"
    return bench
