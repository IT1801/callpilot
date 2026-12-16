from typing import Protocol

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from callpilot.voice.audio_format import WIRE_SAMPLE_RATE


class SupervisorConnection(Protocol):
    """The supervisor's end of the call. Implementations must not raise when the far end is gone."""

    async def send_audio(self, pcm: bytes) -> None: ...

    async def send_message(self, message: dict) -> None: ...

    async def close(self) -> None: ...


class CallerAudioTap(FrameProcessor):
    """Copies the caller's audio to the supervisor while one is connected."""

    def __init__(self, line: "CallLine"):
        super().__init__()
        self._line = line

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            await self._line.forward_caller_audio(frame.audio)
        await self.push_frame(frame, direction)


class SupervisorVoice(FrameProcessor):
    """Sits just before the transport output so the supervisor's voice reaches the caller."""

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)

    async def play(self, pcm: bytes) -> None:
        await self.push_frame(
            OutputAudioRawFrame(audio=pcm, sample_rate=WIRE_SAMPLE_RATE, num_channels=1)
        )

    async def cut_queued_audio(self) -> None:
        await self.push_frame(InterruptionFrame())


class CallLine:
    """What a supervisor needs from one live call: its audio both ways, and a way to hang up."""

    def __init__(self) -> None:
        self.tap = CallerAudioTap(self)
        self.voice = SupervisorVoice()
        self._supervisor: SupervisorConnection | None = None
        self._worker: PipelineWorker | None = None

    @property
    def has_supervisor(self) -> bool:
        return self._supervisor is not None

    def attach_worker(self, worker: PipelineWorker) -> None:
        self._worker = worker

    def attach_supervisor(self, connection: SupervisorConnection) -> None:
        self._supervisor = connection

    def detach_supervisor(self) -> SupervisorConnection | None:
        connection, self._supervisor = self._supervisor, None
        return connection

    def is_attached(self, connection: SupervisorConnection) -> bool:
        return self._supervisor is connection

    async def forward_caller_audio(self, pcm: bytes) -> None:
        if self._supervisor is not None:
            await self._supervisor.send_audio(pcm)

    async def play_supervisor_audio(self, pcm: bytes) -> None:
        await self.voice.play(pcm)

    async def cut_queued_audio(self) -> None:
        await self.voice.cut_queued_audio()

    async def send_to_caller(self, message: dict) -> None:
        await self._worker.queue_frame(OutputTransportMessageUrgentFrame(message=message))

    async def tell_supervisor(self, message: dict) -> None:
        if self._supervisor is not None:
            await self._supervisor.send_message(message)

    async def hang_up(self) -> None:
        await self._worker.stop_when_done()
