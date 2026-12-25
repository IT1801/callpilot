"""A call that code moves to WRAPPING_UP is ended by the watcher, after queued speech is spoken."""

import asyncio
from dataclasses import dataclass, field, replace

import pytest
from pipecat.frames.frames import TranscriptionFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineParams
from pipecat.pipeline.worker import PipelineWorker
from pipecat.utils.time import time_now_iso8601
from pipecat.workers.runner import WorkerRunner

import callpilot.voice.gate as gate_module
from callpilot.audit.trail import AuditTrail
from callpilot.banking.models import CardBlockReason
from callpilot.banking.seed import seed_customers
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolOutcome
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.call_watch import finish_call, watch_call
from callpilot.voice.fakes import FakeTTSService
from callpilot.voice.gate import ConversationGate
from tests.support import FakeClock

TICK = 0.01
SPEAKING_SECONDS = 0.2
GOODBYE = "Thank you. Goodbye."


@dataclass
class FakeWorker:
    stops: int = 0
    queued: list = field(default_factory=list)

    async def queue_frame(self, frame) -> None:
        self.queued.append(frame)

    async def stop_when_done(self) -> None:
        self.stops += 1


class SlowTTS(FakeTTSService):
    """Counts a line as spoken only once it has finished playing, so a cut-off line is missed."""

    async def run_tts(self, text: str, context_id: str):
        await asyncio.sleep(SPEAKING_SECONDS)
        async for frame in super().run_tts(text, context_id):
            yield frame


class SpyHandover:
    def __init__(self) -> None:
        self.agent_ended_call = False

    def note_agent_ended_call(self) -> None:
        self.agent_ended_call = True


class Bench:
    def __init__(self, tmp_path):
        engine = create_db_engine(f"sqlite:///{tmp_path / 'watch.db'}")
        create_tables(engine)
        seed_customers(engine)
        clock = FakeClock()
        desk = CallDesk(engine, clock, AuditTrail(engine, clock), lambda _event: None)
        self.call = desk.open_call("cust-aarav")
        self.session = self.call.session
        self.worker = FakeWorker()


@pytest.fixture
def bench(tmp_path) -> Bench:
    return Bench(tmp_path)


async def finishes_within(seconds: float, awaitable) -> None:
    await asyncio.wait_for(awaitable, timeout=seconds)


# --- finish_call ---


async def test_finishing_a_call_notes_that_the_agent_ended_it_and_stops_the_worker(bench):
    spy = SpyHandover()

    await finish_call(bench.worker, replace(bench.call, handover=spy))

    assert spy.agent_ended_call is True
    assert bench.worker.stops == 1


# --- watch_call ---


async def test_the_watcher_returns_and_stops_the_worker_once_the_call_is_wrapping_up(bench):
    spy = SpyHandover()
    bench.session.state = CallState.WRAPPING_UP

    await finishes_within(2, watch_call(bench.worker, replace(bench.call, handover=spy), TICK))

    assert bench.worker.stops == 1
    assert spy.agent_ended_call is True


async def test_the_watcher_keeps_running_until_the_call_starts_wrapping_up(bench):
    bench.session.state = CallState.T0_OPEN
    watcher = asyncio.create_task(watch_call(bench.worker, bench.call, TICK))

    await asyncio.sleep(TICK * 10)
    still_running = not watcher.done()
    stops_while_open = bench.worker.stops
    bench.session.state = CallState.WRAPPING_UP
    await finishes_within(2, watcher)

    assert still_running is True
    assert stops_while_open == 0
    assert bench.worker.stops == 1


async def test_the_watcher_tells_the_browser_the_last_call_state_before_it_stops(bench):
    bench.session.state = CallState.WRAPPING_UP

    await finishes_within(2, watch_call(bench.worker, bench.call, TICK))

    assert [frame.message["type"] for frame in bench.worker.queued] == ["call_state"]


# --- the race: a goodbye spoken by code is not cut off by the stop ---


async def test_the_goodbye_spoken_by_code_is_still_spoken_when_the_watcher_stops_the_call(
    bench, monkeypatch
):
    bench.session.state = CallState.CONFIRMING_CARD_BLOCK
    bench.session.request_card_block(CardBlockReason.LOST)
    bench.session.card_block.card_ids = ("card-1",)
    bench.session.card_block.card_label = "debit card"

    def say_goodbye_and_wrap_up(_environment, session, _action):
        session.state = CallState.WRAPPING_UP
        return ToolOutcome({"status": "done"}, say=GOODBYE, ends_call=True)

    monkeypatch.setattr(gate_module, "run_code_action", say_goodbye_and_wrap_up)
    tts = SlowTTS()
    gate = ConversationGate(
        bench.session,
        bench.call.recorder,
        bench.call.handover,
        bench.call.tool_environment,
    )
    worker = PipelineWorker(
        Pipeline([gate, tts]),
        params=PipelineParams(audio_out_sample_rate=WIRE_SAMPLE_RATE),
        enable_rtvi=False,
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    watcher = asyncio.create_task(watch_call(worker, bench.call, tick_seconds=0.001))

    await worker.queue_frame(
        TranscriptionFrame("yes", "caller", time_now_iso8601(), finalized=True)
    )
    await finishes_within(10, runner.run())
    await finishes_within(2, watcher)

    assert tts.spoken_texts == [GOODBYE]


async def test_speech_queued_before_the_stop_is_spoken_before_the_pipeline_ends(bench):
    tts = SlowTTS()
    worker = PipelineWorker(
        Pipeline([tts]),
        params=PipelineParams(audio_out_sample_rate=WIRE_SAMPLE_RATE),
        enable_rtvi=False,
    )
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await worker.queue_frame(TTSSpeakFrame(GOODBYE, append_to_context=False))

    await finish_call(worker, bench.call)
    await finishes_within(10, runner.run())

    assert tts.spoken_texts == [GOODBYE]
