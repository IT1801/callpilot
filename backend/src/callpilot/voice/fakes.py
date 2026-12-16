import asyncio
from collections.abc import AsyncGenerator, Callable, Collection, Sequence

from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import (
    Frame,
    FunctionCallFromLLM,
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
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import LLMService
from pipecat.services.stt_service import STTService
from pipecat.services.tts_service import TTSService
from pipecat.utils.time import time_now_iso8601

from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.fake_brain import DEFAULT_REPLY, FakeReply, FakeToolCall

Brain = Callable[[Sequence, Collection[str]], FakeReply]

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
    """Scripted model. `replies` are plain text or FakeToolCall, used one per model run.

    Without a script, `brain` decides each reply from the conversation and the tools offered.
    With neither, it always answers with the default text. Scripts should end with text.
    """

    def __init__(
        self,
        replies: list[FakeReply] | None = None,
        end_delay_seconds: float = 0.0,
        brain: Brain | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._end_delay_seconds = end_delay_seconds
        self._replies = replies
        self._brain = brain
        self._reply_count = 0
        self.received_contexts: list[LLMContextFrame] = []
        self.offered_tool_names: list[list[str]] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            self.received_contexts.append(frame)
            self.offered_tool_names.append(_tool_names_in(frame.context))
            await self._reply(frame.context)
        else:
            await self.push_frame(frame, direction)

    async def _reply(self, context: LLMContext) -> None:
        reply = self._next_reply(context)
        await self.push_frame(LLMFullResponseStartFrame())
        if isinstance(reply, FakeToolCall):
            await self._call_tool(reply, context)
        else:
            await self.push_frame(LLMTextFrame(reply))
        await asyncio.sleep(self._end_delay_seconds)
        await self.push_frame(LLMFullResponseEndFrame())

    def _next_reply(self, context: LLMContext) -> FakeReply:
        self._reply_count += 1
        if self._replies:
            return self._scripted_reply(self._reply_count - 1)
        if self._brain is not None:
            return self._brain(context.messages, self.offered_tool_names[-1])
        return DEFAULT_REPLY

    def _scripted_reply(self, index: int) -> FakeReply:
        if index < len(self._replies):
            return self._replies[index]
        texts = [reply for reply in self._replies if isinstance(reply, str)]
        return texts[-1] if texts else DEFAULT_REPLY

    async def _call_tool(self, call: FakeToolCall, context: LLMContext) -> None:
        function_call = FunctionCallFromLLM(
            function_name=call.name,
            tool_call_id=f"fake-call-{self._reply_count}",
            arguments=call.arguments,
            context=context,
        )
        await self.run_function_calls([function_call])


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


def _tool_names_in(context: LLMContext) -> list[str]:
    tools = context.tools
    if not isinstance(tools, ToolsSchema):
        return []
    return [tool.name for tool in tools.standard_tools]


def _is_fake_utterance(message: object) -> bool:
    return isinstance(message, dict) and message.get("type") == FAKE_UTTERANCE_MESSAGE
