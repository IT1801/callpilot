import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import numpy as np
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    InterruptionFrame,
    LLMTextFrame,
    MetricsFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

from timings import (
    NANOS_PER_MILLI,
    TurnMarks,
    barge_in_record,
    build_turn_timing,
    discarded_record,
    error_record,
)

NANOS_PER_SECOND = 1_000_000_000
VOICED_RMS_THRESHOLD = 500
NO_AGENT_AUDIO_TIMEOUT_S = 10
PLAYBACK_REPORT_TIMEOUT_S = 5

USER_STARTED_FRAMES = (UserStartedSpeakingFrame, ProposedUserStartedSpeakingFrame)
END_OF_SPEECH_FRAMES = (ProposedUserStoppedSpeakingFrame, UserStoppedSpeakingFrame)


@dataclass
class TrackerOutput:
    records: list[dict] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)


@dataclass
class PendingBargeIn:
    turn_id: int
    server_ms: float


class TurnTimingTracker:
    def __init__(self):
        self._next_turn_id = 1
        self._marks: TurnMarks | None = None
        self._early_stt_final_ns: int | None = None
        self._last_voiced_audio_ns: int | None = None
        self._rtt_ms: float | None = None
        self._bot_speaking = False
        self._barge_in_started_ns: int | None = None
        self._pending_barge_in: PendingBargeIn | None = None
        self._completed_marks: TurnMarks | None = None

    def handle(self, frame: Frame, now_ns: int) -> TrackerOutput:
        output = TrackerOutput()
        self._expire_stalled_turn(now_ns, output)
        self._dispatch(frame, now_ns, output)
        return output

    def _dispatch(self, frame: Frame, now_ns: int, output: TrackerOutput) -> None:
        if isinstance(frame, InputAudioRawFrame):
            self._note_caller_audio(frame, now_ns)
        elif isinstance(frame, USER_STARTED_FRAMES):
            self._note_caller_started(now_ns, output)
        elif isinstance(frame, END_OF_SPEECH_FRAMES):
            self._begin_turn(now_ns, output)
        elif isinstance(frame, TranscriptionFrame):
            self._note_stt_final(now_ns)
        elif isinstance(frame, LLMTextFrame):
            self._mark_once("llm_first_token_ns", now_ns)
        elif isinstance(frame, TTSStartedFrame):
            self._mark_once("tts_start_ns", now_ns)
        elif isinstance(frame, TTSAudioRawFrame):
            self._mark_once("tts_first_audio_ns", now_ns)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._note_bot_started(now_ns, output)
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
        elif isinstance(frame, InterruptionFrame):
            self._note_interruption(now_ns)
        elif isinstance(frame, InputTransportMessageFrame):
            self._handle_browser_message(frame.message, output)
        elif isinstance(frame, MetricsFrame):
            self._note_pipecat_metrics(frame)
        elif isinstance(frame, ErrorFrame):
            self._note_error(frame, output)

    def _note_caller_audio(self, frame: InputAudioRawFrame, now_ns: int) -> None:
        if self._marks is None and is_voiced(frame.audio):
            self._last_voiced_audio_ns = now_ns

    def _note_caller_started(self, now_ns: int, output: TrackerOutput) -> None:
        self._early_stt_final_ns = None
        if self._bot_speaking and self._barge_in_started_ns is None:
            self._barge_in_started_ns = now_ns
        if self._marks is not None and self._marks.sent_ns is None:
            output.records.append(discarded_record(self._marks.turn_id, "caller_resumed"))
            self._marks = None

    def _begin_turn(self, now_ns: int, output: TrackerOutput) -> None:
        if self._marks is not None:
            return
        if self._completed_marks is not None:
            output.records.append(discarded_record(self._next_turn_id, "overlapping_turn"))
            self._next_turn_id += 1
            return
        self._marks = TurnMarks(
            turn_id=self._next_turn_id,
            end_of_speech_ns=now_ns,
            last_voiced_audio_ns=self._last_voiced_audio_ns,
            stt_final_ns=self._early_stt_final_ns,
        )
        self._next_turn_id += 1
        self._early_stt_final_ns = None

    def _note_stt_final(self, now_ns: int) -> None:
        if self._marks is None:
            self._early_stt_final_ns = self._early_stt_final_ns or now_ns
        elif self._marks.stt_final_ns is None:
            self._marks.stt_final_ns = now_ns

    def _mark_once(self, mark_name: str, now_ns: int) -> None:
        marks = self._marks
        if marks is None or getattr(marks, mark_name) is not None:
            return
        setattr(marks, mark_name, now_ns)

    def _note_bot_started(self, now_ns: int, output: TrackerOutput) -> None:
        self._bot_speaking = True
        marks = self._marks
        if marks is None or marks.sent_ns is not None:
            return
        marks.sent_ns = now_ns
        self._completed_marks = marks
        self._marks = None
        output.messages.append({"type": "turn_start", "turn_id": marks.turn_id})

    def _note_interruption(self, now_ns: int) -> None:
        if self._barge_in_started_ns is None:
            return
        server_ms = (now_ns - self._barge_in_started_ns) / NANOS_PER_MILLI
        self._pending_barge_in = PendingBargeIn(self._next_turn_id - 1, server_ms)
        self._barge_in_started_ns = None

    def _handle_browser_message(self, message: dict, output: TrackerOutput) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ping":
            output.messages.append({"type": "pong", "id": message.get("id")})
        elif kind == "rtt":
            self._rtt_ms = float(message["ms"])
        elif kind == "playback_started":
            self._finish_turn(message, output)
        elif kind == "playback_stopped":
            self._finish_barge_in(message, output)

    def _finish_turn(self, message: dict, output: TrackerOutput) -> None:
        marks = self._completed_marks
        if marks is None or message.get("turn_id") != marks.turn_id:
            return
        timing = build_turn_timing(marks, self._rtt_ms, float(message["delay_ms"]))
        output.records.append(timing.to_record())
        self._completed_marks = None

    def _finish_barge_in(self, message: dict, output: TrackerOutput) -> None:
        pending, self._pending_barge_in = self._pending_barge_in, None
        if pending is None:
            return
        output.records.append(
            barge_in_record(
                pending.turn_id, pending.server_ms, self._rtt_ms, float(message["delay_ms"])
            )
        )

    def _note_pipecat_metrics(self, frame: MetricsFrame) -> None:
        target = self._marks or self._completed_marks
        if target is None:
            return
        for data in frame.data:
            target.pipecat_metrics.append(describe_pipecat_metric(data))

    def _note_error(self, frame: ErrorFrame, output: TrackerOutput) -> None:
        step = step_from_processor(getattr(frame, "processor", None))
        marks = self._marks or self._completed_marks
        turn_id = marks.turn_id if marks else None
        output.records.append(error_record(turn_id, step, str(frame.error)))
        self._abandon_turn()

    def _expire_stalled_turn(self, now_ns: int, output: TrackerOutput) -> None:
        marks = self._marks
        if marks is not None:
            waited_s = (now_ns - marks.end_of_speech_ns) / NANOS_PER_SECOND
            if waited_s > NO_AGENT_AUDIO_TIMEOUT_S:
                self._fail_turn(marks.turn_id, first_missing_step(marks), "timeout", output)
        completed = self._completed_marks
        if completed is not None:
            waited_s = (now_ns - completed.sent_ns) / NANOS_PER_SECOND
            if waited_s > PLAYBACK_REPORT_TIMEOUT_S:
                self._fail_turn(completed.turn_id, "playback", "timeout", output)

    def _fail_turn(self, turn_id: int, step: str, message: str, output: TrackerOutput) -> None:
        output.records.append(error_record(turn_id, step, message))
        self._abandon_turn()

    def _abandon_turn(self) -> None:
        self._marks = None
        self._completed_marks = None


def is_voiced(pcm16_audio: bytes) -> bool:
    samples = np.frombuffer(pcm16_audio, dtype=np.int16).astype(np.float64)
    if samples.size == 0:
        return False
    return float(np.sqrt(np.mean(samples**2))) > VOICED_RMS_THRESHOLD


def first_missing_step(marks: TurnMarks) -> str:
    if marks.stt_final_ns is None:
        return "stt"
    if marks.tts_start_ns is None:
        return "llm"
    return "tts"


def step_from_processor(processor: object) -> str:
    name = type(processor).__name__.upper() if processor is not None else ""
    for step in ("STT", "LLM", "TTS"):
        if step in name:
            return step.lower()
    return "pipeline"


def describe_pipecat_metric(data: object) -> dict:
    return {
        "kind": type(data).__name__,
        "processor": getattr(data, "processor", None),
        "model": getattr(data, "model", None),
        "value_s": getattr(data, "value", None),
    }


RecordSink = Callable[[dict], Awaitable[None]]
MessageSender = Callable[[dict], Awaitable[None]]


class TurnTimingObserver(BaseObserver):
    def __init__(
        self,
        on_record: RecordSink,
        send_message: MessageSender,
        clock_ns: Callable[[], int] = time.monotonic_ns,
        tracker: TurnTimingTracker | None = None,
    ):
        super().__init__(observe_every_push=False)
        self._on_record = on_record
        self._send_message = send_message
        self._clock_ns = clock_ns
        self._tracker = tracker or TurnTimingTracker()

    async def on_push_frame(self, data: FramePushed) -> None:
        output = self._tracker.handle(data.frame, self._clock_ns())
        for record in output.records:
            await self._on_record(record)
        for message in output.messages:
            await self._send_message(message)
