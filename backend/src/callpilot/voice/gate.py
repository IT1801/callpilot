from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InterimTranscriptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMMessagesTransformFrame,
    LLMSetToolsFrame,
    LLMTextFrame,
    OutputTransportMessageUrgentFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.utils.types import NOT_GIVEN

from callpilot.conversation.handover_flow import HandoverFlow
from callpilot.conversation.models import RecordedTurn, Speaker
from callpilot.conversation.recorder import CallRecorder
from callpilot.conversation.session import (
    AskLLM,
    CallSession,
    RunCodeAction,
    SpeakExact,
)
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_code_action
from callpilot.conversation.tool_types import ToolEnvironment
from callpilot.conversation.tools import ToolSpec

CALLER_SPEECH_EVENTS = (
    InterimTranscriptionFrame,
    ProposedUserStartedSpeakingFrame,
    ProposedUserStoppedSpeakingFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)


def to_tools_schema(tools: tuple[ToolSpec, ...]) -> ToolsSchema | object:
    if not tools:
        return NOT_GIVEN
    return ToolsSchema(
        standard_tools=[
            FunctionSchema(
                name=tool.name,
                description=tool.description,
                properties=tool.properties,
                required=list(tool.required),
            )
            for tool in tools
        ]
    )


def replace_system_prompt(prompt: str):
    def transform(messages: list) -> list:
        others = [message for message in messages if message.get("role") != "system"]
        return [{"role": "system", "content": prompt}, *others]

    return transform


def apply_state_to_context(context: LLMContext, session: CallSession) -> None:
    reply = session.ask_llm()
    context.set_tools(to_tools_schema(reply.tools))
    context.transform_messages(replace_system_prompt(reply.system_prompt))


def transcript_message_frame(turn: RecordedTurn | None) -> list[Frame]:
    if turn is None:
        return []
    return [OutputTransportMessageUrgentFrame(message=turn.as_client_message())]


async def speak_exact(
    processor: FrameProcessor,
    session: CallSession,
    recorder: CallRecorder,
    handover: HandoverFlow,
    reply: SpeakExact,
) -> None:
    if reply.consent is not None:
        recorder.record_consent(reply.consent)
    ai_turn = recorder.record_turn(session, Speaker.AI, reply.text, reply.action)
    if reply.ends_recording:
        session.close_recording()
    for message in transcript_message_frame(ai_turn):
        await processor.push_frame(message)
    await processor.push_frame(TTSSpeakFrame(reply.text, append_to_context=False))
    if reply.ends_call:
        session.wrap_up()
    handover.start_if_waiting()


class AudioGate(FrameProcessor):
    def __init__(self, session: CallSession):
        super().__init__()
        self._session = session

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame) and self._session.recording_closed:
            return
        await self.push_frame(frame, direction)


class ConversationGate(FrameProcessor):
    def __init__(
        self,
        session: CallSession,
        recorder: CallRecorder,
        handover: HandoverFlow,
        environment: ToolEnvironment | None = None,
    ):
        super().__init__()
        self._session = session
        self._recorder = recorder
        self._handover = handover
        self._environment = environment

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame):
            await self._handle_final_transcription(frame)
        elif not self._is_dropped_during_takeover(frame):
            await self.push_frame(frame, direction)

    def _is_dropped_during_takeover(self, frame: Frame) -> bool:
        return self._session.state is CallState.HANDED_OVER and isinstance(
            frame, CALLER_SPEECH_EVENTS
        )

    async def _handle_final_transcription(self, frame: TranscriptionFrame) -> None:
        customer_turn = self._recorder.record_turn(self._session, Speaker.CUSTOMER, frame.text)
        await self._push_all(transcript_message_frame(customer_turn))
        reply = self._session.handle_utterance(frame.text)
        if isinstance(reply, SpeakExact):
            await self._speak_exact(reply)
        elif isinstance(reply, AskLLM):
            await self._ask_llm(reply, frame)
        elif isinstance(reply, RunCodeAction):
            await self._run_code_action(reply)

    async def _speak_exact(self, reply: SpeakExact) -> None:
        await speak_exact(self, self._session, self._recorder, self._handover, reply)

    async def _run_code_action(self, reply: RunCodeAction) -> None:
        outcome = run_code_action(self._environment, self._session, reply.action)
        if outcome.say is not None:
            await self._speak_exact(
                SpeakExact(outcome.say, action=outcome.action, ends_call=outcome.ends_call)
            )

    async def _ask_llm(self, reply: AskLLM, frame: TranscriptionFrame) -> None:
        await self.push_frame(LLMSetToolsFrame(tools=to_tools_schema(reply.tools)))
        await self.push_frame(LLMMessagesTransformFrame(replace_system_prompt(reply.system_prompt)))
        await self.push_frame(frame)

    async def _push_all(self, frames: list[Frame]) -> None:
        for frame in frames:
            await self.push_frame(frame)


class AgentReplyRecorder(FrameProcessor):
    def __init__(self, session: CallSession, recorder: CallRecorder):
        super().__init__()
        self._session = session
        self._recorder = recorder
        self._reply_parts: list[str] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMFullResponseStartFrame):
            self._reply_parts = []
        elif isinstance(frame, LLMTextFrame):
            self._reply_parts.append(frame.text)
        elif isinstance(frame, LLMFullResponseEndFrame):
            await self._record_reply()
        await self.push_frame(frame, direction)

    async def _record_reply(self) -> None:
        text = "".join(self._reply_parts).strip()
        self._reply_parts = []
        if not text or self._session.state is CallState.HANDED_OVER:
            return
        turn = self._recorder.record_turn(self._session, Speaker.AI, text)
        for frame in transcript_message_frame(turn):
            await self.push_frame(frame)
