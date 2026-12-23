from dataclasses import dataclass, field

from pipecat.frames.frames import Frame, SystemFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from callpilot.conversation.handover_flow import HandoverFlow
from callpilot.conversation.models import Speaker
from callpilot.conversation.passcode_flow import KEYPAD_ENTRY_TURN_TEXT, handle_keypad_entry
from callpilot.conversation.recorder import CallRecorder
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolEnvironment
from callpilot.voice.gate import speak_exact, transcript_message_frame


@dataclass
class KeypadEntryFrame(SystemFrame):
    """Digits the caller typed on the keypad. Never printed, logged or transcribed."""

    digits: str = field(repr=False)


class KeypadGate(FrameProcessor):
    """Takes keypad entries off the line, so the digits never reach speech-to-text or the model."""

    def __init__(
        self,
        session: CallSession,
        recorder: CallRecorder,
        handover: HandoverFlow,
        environment: ToolEnvironment,
    ):
        super().__init__()
        self._session = session
        self._recorder = recorder
        self._handover = handover
        self._environment = environment

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if not isinstance(frame, KeypadEntryFrame):
            await self.push_frame(frame, direction)
        elif self._session.state is CallState.AWAITING_PASSCODE:
            await self._handle_entry(frame)

    async def _handle_entry(self, frame: KeypadEntryFrame) -> None:
        entry_turn = self._recorder.record_turn(
            self._session, Speaker.CUSTOMER, KEYPAD_ENTRY_TURN_TEXT
        )
        for message in transcript_message_frame(entry_turn):
            await self.push_frame(message)
        reply = handle_keypad_entry(self._environment, self._session, frame.digits)
        await speak_exact(self, self._session, self._recorder, self._handover, reply)
