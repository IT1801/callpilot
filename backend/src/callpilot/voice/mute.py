from pipecat.frames.frames import Frame, OutputAudioRawFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState

AGENT_OUTPUT_FRAMES = (OutputAudioRawFrame, TTSSpeakFrame)


class TakeoverMute(FrameProcessor):
    def __init__(self, session: CallSession):
        super().__init__()
        self._session = session

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        is_muted = self._session.state is CallState.HANDED_OVER
        if is_muted and isinstance(frame, AGENT_OUTPUT_FRAMES):
            return
        await self.push_frame(frame, direction)
