import asyncio
from collections.abc import Awaitable, Callable

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    TranscriptionFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.stt_service import STTService
from pipecat.workers.runner import WorkerRunner

from callpilot.voice.audio_format import WIRE_SAMPLE_RATE

UtteranceHandler = Callable[[str], Awaitable[None]]


class _UtteranceSink(FrameProcessor):
    def __init__(self, on_utterance: UtteranceHandler):
        super().__init__()
        self._on_utterance = on_utterance

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame):
            await self._on_utterance(frame.text)
        else:
            await self.push_frame(frame, direction)


class SupervisorListener:
    """Turns the supervisor's microphone into finished utterances, with its own speech-to-text."""

    def __init__(self, stt: STTService, on_utterance: UtteranceHandler):
        self._worker = PipelineWorker(
            Pipeline([stt, _UtteranceSink(on_utterance)]),
            params=PipelineParams(audio_in_sample_rate=WIRE_SAMPLE_RATE),
            enable_rtvi=False,
        )
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(self._worker)
        self._task = asyncio.create_task(runner.run())

    async def hear_audio(self, pcm: bytes) -> None:
        await self._worker.queue_frame(
            InputAudioRawFrame(audio=pcm, sample_rate=WIRE_SAMPLE_RATE, num_channels=1)
        )

    async def hear_message(self, message: dict) -> None:
        await self._worker.queue_frame(InputTransportMessageFrame(message=message))

    async def stop(self) -> None:
        if self._task is None:
            return
        await self._worker.cancel()
        await self._task
        self._task = None
