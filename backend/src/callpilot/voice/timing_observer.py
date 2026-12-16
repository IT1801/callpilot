import time
from collections.abc import Awaitable, Callable

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    Frame,
    InputTransportMessageFrame,
    LLMTextFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

from callpilot.conversation.models import StepTimings
from callpilot.voice.timings import TurnMarks, build_step_timings

CALLER_STARTED_FRAMES = (UserStartedSpeakingFrame, ProposedUserStartedSpeakingFrame)
END_OF_SPEECH_FRAMES = (ProposedUserStoppedSpeakingFrame, UserStoppedSpeakingFrame)

TimingsSink = Callable[[StepTimings], None]
TurnStartedSink = Callable[[int], None]
MessageSender = Callable[[dict], Awaitable[None]]


class TurnTimingTracker:
    def __init__(self) -> None:
        self._next_turn_id = 1
        self._marks: TurnMarks | None = None
        self._early_stt_final_ns: int | None = None
        self._sent_marks: TurnMarks | None = None
        self._rtt_ms: float | None = None

    def handle(self, frame: Frame, now_ns: int) -> tuple[list[StepTimings], list[dict]]:
        timings: list[StepTimings] = []
        messages: list[dict] = []
        if isinstance(frame, CALLER_STARTED_FRAMES):
            self._note_caller_started()
        elif isinstance(frame, END_OF_SPEECH_FRAMES):
            self._begin_turn(now_ns)
        elif isinstance(frame, TranscriptionFrame):
            self._note_stt_final(now_ns)
        elif isinstance(frame, LLMTextFrame):
            self._mark_once("llm_first_token_ns", now_ns)
        elif isinstance(frame, TTSStartedFrame):
            self._mark_once("tts_start_ns", now_ns)
        elif isinstance(frame, TTSAudioRawFrame):
            self._mark_first_audio_of_current_reply(now_ns)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._note_bot_started(now_ns, messages)
        elif isinstance(frame, InputTransportMessageFrame):
            self._handle_browser_message(frame.message, timings, messages)
        return timings, messages

    def _note_caller_started(self) -> None:
        marks = self._marks
        if marks is None:
            self._early_stt_final_ns = None
        elif marks.sent_ns is None and marks.stt_final_ns is None:
            self._marks = None

    def _begin_turn(self, now_ns: int) -> None:
        if self._marks is not None:
            return
        self._marks = TurnMarks(
            turn_id=self._next_turn_id,
            end_of_speech_ns=now_ns,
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
        if self._marks is not None and getattr(self._marks, mark_name) is None:
            setattr(self._marks, mark_name, now_ns)

    def _mark_first_audio_of_current_reply(self, now_ns: int) -> None:
        if self._marks is not None and self._marks.tts_start_ns is not None:
            self._mark_once("tts_first_audio_ns", now_ns)

    def _note_bot_started(self, now_ns: int, messages: list[dict]) -> None:
        marks = self._marks
        if marks is None or not _is_complete(marks):
            return
        marks.sent_ns = now_ns
        self._sent_marks = marks
        self._marks = None
        messages.append({"type": "turn_start", "turn_id": marks.turn_id})

    def _handle_browser_message(
        self, message: object, timings: list[StepTimings], messages: list[dict]
    ) -> None:
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "ping":
            messages.append({"type": "pong", "id": message.get("id")})
        elif kind == "rtt":
            self._rtt_ms = float(message["ms"])
        elif kind == "playback_started":
            self._finish_turn(message, timings)

    def _finish_turn(self, message: dict, timings: list[StepTimings]) -> None:
        marks = self._sent_marks
        if marks is None or message.get("turn_id") != marks.turn_id:
            return
        timings.append(build_step_timings(marks, self._rtt_ms, float(message["delay_ms"])))
        self._sent_marks = None


def _is_complete(marks: TurnMarks) -> bool:
    return None not in (marks.stt_final_ns, marks.tts_start_ns, marks.tts_first_audio_ns)


class TurnTimingObserver(BaseObserver):
    def __init__(
        self,
        on_timings: TimingsSink,
        send_message: MessageSender,
        clock_ns: Callable[[], int] = time.monotonic_ns,
        tracker: TurnTimingTracker | None = None,
        on_turn_started: TurnStartedSink = lambda _turn_id: None,
    ):
        super().__init__(observe_every_push=False)
        self._on_timings = on_timings
        self._on_turn_started = on_turn_started
        self._send_message = send_message
        self._clock_ns = clock_ns
        self._tracker = tracker or TurnTimingTracker()

    async def on_push_frame(self, data: FramePushed) -> None:
        timings, messages = self._tracker.handle(data.frame, self._clock_ns())
        for step_timings in timings:
            self._on_timings(step_timings)
        for message in messages:
            if message["type"] == "turn_start":
                self._on_turn_started(message["turn_id"])
            await self._send_message(message)
