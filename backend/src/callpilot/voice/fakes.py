from collections.abc import AsyncGenerator

from pipecat.frames.frames import (
    Frame,
    InputTransportMessageFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import LLMService
from pipecat.services.stt_service import STTService
from pipecat.services.tts_service import TTSService
from pipecat.utils.time import time_now_iso8601

from callpilot.voice.audio_format import WIRE_SAMPLE_RATE

FAKE_UTTERANCE_MESSAGE = "fake_utterance"
FAKE_SPEECH_SECONDS = 0.3
BYTES_PER_SAMPLE = 2


class FakeSTTService(STTService):
    """Turns {"type": "fake_utterance", "text": ...} browser messages into caller speech."""

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame | None]:
        yield None

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputTransportMessageFrame) and _is_fake_utterance(frame.message):
            await self._speak(frame.message["text"])

    async def _speak(self, text: str) -> None:
        await self.broadcast_frame(ProposedUserStartedSpeakingFrame)
        await self.broadcast_frame(ProposedUserStoppedSpeakingFrame)
        await self.push_frame(
            TranscriptionFrame(text, self._user_id, time_now_iso8601(), finalized=True)
        )


class FakeLLMService(LLMService):
    def __init__(self, replies: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self._replies = replies or ["I can't help with that here. Shall I connect you to a person?"]
        self._reply_count = 0
        self.received_contexts: list[LLMContextFrame] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            self.received_contexts.append(frame)
            await self._reply()
        else:
            await self.push_frame(frame, direction)

    async def _reply(self) -> None:
        reply = self._replies[min(self._reply_count, len(self._replies) - 1)]
        self._reply_count += 1
        await self.push_frame(LLMFullResponseStartFrame())
        await self.push_frame(LLMTextFrame(reply))
        await self.push_frame(LLMFullResponseEndFrame())


class FakeTTSService(TTSService):
    def __init__(self, **kwargs):
        super().__init__(
            sample_rate=WIRE_SAMPLE_RATE, push_start_frame=True, push_stop_frames=True, **kwargs
        )
        self.spoken_texts: list[str] = []

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None]:
        self.spoken_texts.append(text)
        silence = bytes(int(WIRE_SAMPLE_RATE * FAKE_SPEECH_SECONDS) * BYTES_PER_SAMPLE)
        yield TTSAudioRawFrame(
            audio=silence, sample_rate=WIRE_SAMPLE_RATE, num_channels=1, context_id=context_id
        )


def _is_fake_utterance(message: object) -> bool:
    return isinstance(message, dict) and message.get("type") == FAKE_UTTERANCE_MESSAGE
