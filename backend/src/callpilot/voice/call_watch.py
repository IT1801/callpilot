import asyncio

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    InterimTranscriptionFrame,
    OutputTransportMessageUrgentFrame,
    ProposedUserStartedSpeakingFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.pipeline.worker import PipelineWorker

from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.models import Speaker
from callpilot.conversation.recorder import OpenCall
from callpilot.conversation.session import CallSession
from callpilot.conversation.silence import SilenceWatch
from callpilot.voice.gate import transcript_message_frame
from callpilot.voice.keypad import KeypadEntryFrame

CALLER_ACTIVITY_FRAMES = (
    UserStartedSpeakingFrame,
    ProposedUserStartedSpeakingFrame,
    InterimTranscriptionFrame,
    TranscriptionFrame,
    KeypadEntryFrame,
)
WATCH_TICK_SECONDS = 0.25


class CallActivityObserver(BaseObserver):
    """Tells the silence watch when the agent or the caller is speaking, and notes provider errors."""

    def __init__(self, session: CallSession, silence: SilenceWatch):
        super().__init__(observe_every_push=False)
        self._session = session
        self._silence = silence

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        if isinstance(frame, BotStartedSpeakingFrame):
            self._silence.agent_started_speaking()
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._silence.agent_stopped_speaking(self._session.expects_caller_speech)
        elif isinstance(frame, CALLER_ACTIVITY_FRAMES):
            self._silence.caller_active()
        elif isinstance(frame, ErrorFrame):
            self._log_provider_error(frame, data.source)

    def _log_provider_error(self, frame: ErrorFrame, source: object) -> None:
        error_type = type(frame.exception).__name__ if frame.exception else "ErrorFrame"
        step = type(frame.processor or source).__name__
        logger.error(
            f"call_id={self._session.call_id} provider error type={error_type} step={step}"
        )


def call_state_message(session: CallSession) -> dict:
    return {
        "type": "call_state",
        "tier": session.tier.value,
        "awaitingPasscode": session.is_waiting_for_a_code,
    }


async def announce_call_state_changes(
    worker: PipelineWorker, session: CallSession, last_sent: dict | None
) -> dict:
    message = call_state_message(session)
    if message != last_sent:
        await worker.queue_frame(OutputTransportMessageUrgentFrame(message=message))
    return message


async def watch_call(
    worker: PipelineWorker, call: OpenCall, tick_seconds: float = WATCH_TICK_SECONDS
) -> None:
    last_call_state: dict | None = None
    while True:
        call.takeover.release_if_supervisor_never_connected()
        last_call_state = await announce_call_state_changes(worker, call.session, last_call_state)
        if call.session.is_wrapping_up:
            await finish_call(worker, call)
            return
        action = (
            call.handover.next_action()
            or call.silence.next_action()
            or call.passcode_watch.next_action()
        )
        if action is not None:
            await speak_line(worker, call, action)
            call.handover.start_if_waiting()
            if action.ends_call:
                return
        await asyncio.sleep(tick_seconds)


async def speak_line(worker: PipelineWorker, call: OpenCall, action: SpeakLine) -> None:
    turn = call.recorder.record_turn(call.session, Speaker.AI, action.text)
    await worker.queue_frames(
        [*transcript_message_frame(turn), TTSSpeakFrame(action.text, append_to_context=False)]
    )
    if action.ends_call:
        await end_call(worker, call, action)


async def end_call(worker: PipelineWorker, call: OpenCall, action: SpeakLine) -> None:
    if action.abandons_call:
        call.recorder.mark_abandoned()
    await finish_call(worker, call)


async def finish_call(worker: PipelineWorker, call: OpenCall) -> None:
    call.handover.note_agent_ended_call()
    await worker.stop_when_done()
