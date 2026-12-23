"""What the voice pipeline lets through once a supervisor has the call."""

import pytest
from pipecat.frames.frames import (
    EndFrame,
    InputAudioRawFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    OutputAudioRawFrame,
    OutputTransportMessageUrgentFrame,
    ProposedUserStartedSpeakingFrame,
    TextFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
)
from pipecat.tests.utils import run_test
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.models import Speaker, Turn
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.gate import AgentReplyRecorder, AudioGate, ConversationGate
from callpilot.voice.mute import TakeoverMute
from tests.support import FakeClock

AUDIO = InputAudioRawFrame(audio=bytes(640), sample_rate=16000, num_channels=1)


class Bench:
    def __init__(self, tmp_path):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'gates.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        clock = FakeClock()
        desk = CallDesk(self.engine, clock, AuditTrail(self.engine, clock), lambda _event: None)
        self.call = desk.open_call("cust-aarav")
        self.session = self.call.session

    def hand_over(self) -> None:
        self.session.state = CallState.AWAITING_HUMAN
        self.session.hand_over_to_supervisor()

    def stored_turns(self) -> list[tuple[Speaker, str]]:
        with Session(self.engine) as db:
            return [(t.speaker, t.text) for t in db.exec(select(Turn).order_by(Turn.id))]


@pytest.fixture
def bench(tmp_path) -> Bench:
    return Bench(tmp_path)


async def frames_through(processor, *frames) -> list:
    down, _up = await run_test(processor, frames_to_send=list(frames))
    return [frame for frame in down if not isinstance(frame, EndFrame)]


def audio_out() -> OutputAudioRawFrame:
    return OutputAudioRawFrame(audio=bytes(640), sample_rate=16000, num_channels=1)


# --- the AI goes silent ---


async def test_during_a_takeover_agent_speech_and_audio_are_dropped(bench):
    bench.hand_over()

    passed = await frames_through(
        TakeoverMute(bench.session),
        audio_out(),
        TTSSpeakFrame("Still connecting", append_to_context=False),
        InterruptionFrame(),
    )

    assert passed == []


async def test_during_a_takeover_frames_that_are_not_agent_speech_still_pass(bench):
    bench.hand_over()

    passed = await frames_through(TakeoverMute(bench.session), TextFrame("kept"))

    assert [f.text for f in passed] == ["kept"]


async def test_outside_a_takeover_agent_speech_passes_through(bench):
    bench.session.state = CallState.AWAITING_HUMAN

    passed = await frames_through(
        TakeoverMute(bench.session),
        TTSSpeakFrame("Still connecting", append_to_context=False),
        audio_out(),
    )

    assert [type(f) for f in passed] == [TTSSpeakFrame, OutputAudioRawFrame]


async def test_agent_speech_resumes_after_an_undo(bench):
    bench.session.state = CallState.AWAITING_HUMAN
    bench.hand_over()
    bench.session.return_to_hold()

    passed = await frames_through(TakeoverMute(bench.session), TTSSpeakFrame("Hello"))

    assert len(passed) == 1


# --- recording gate ---


async def test_caller_audio_is_dropped_while_recording_is_closed(bench):
    bench.session.close_recording()

    assert await frames_through(AudioGate(bench.session), AUDIO) == []


async def test_caller_audio_flows_again_once_a_supervisor_has_the_call(bench):
    bench.session.close_recording()
    bench.hand_over()

    passed = await frames_through(AudioGate(bench.session), AUDIO)

    assert [type(f) for f in passed] == [InputAudioRawFrame]


# --- the model is not asked ---


async def test_a_caller_utterance_during_a_takeover_is_recorded_but_never_reaches_the_model(bench):
    bench.hand_over()
    gate = ConversationGate(bench.session, bench.call.recorder, bench.call.handover)

    passed = await frames_through(
        gate,
        TranscriptionFrame("my card is lost", "caller", "2026-03-02T10:00:00Z", finalized=True),
    )

    assert [type(f) for f in passed] == [OutputTransportMessageUrgentFrame]
    assert passed[0].message["speaker"] == "customer"
    assert bench.stored_turns()[-1] == (Speaker.CUSTOMER, "my card is lost")


async def test_caller_speech_events_are_swallowed_during_a_takeover(bench):
    bench.hand_over()
    gate = ConversationGate(bench.session, bench.call.recorder, bench.call.handover)

    passed = await frames_through(
        gate, UserStartedSpeakingFrame(), ProposedUserStartedSpeakingFrame()
    )

    assert passed == []


async def test_a_model_reply_that_finishes_after_the_takeover_began_is_not_recorded(bench):
    bench.hand_over()
    recorder = AgentReplyRecorder(bench.session, bench.call.recorder)

    await frames_through(
        recorder,
        LLMFullResponseStartFrame(),
        LLMTextFrame("Let me check that for you."),
        LLMFullResponseEndFrame(),
    )

    assert bench.stored_turns() == []
