from pipecat.frames.frames import Frame, LLMContextFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class FillerPhraseProcessor(FrameProcessor):
    def __init__(self, phrase: str, **kwargs):
        super().__init__(**kwargs)
        self._phrase = phrase

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame) and direction == FrameDirection.DOWNSTREAM:
            await self.push_frame(TTSSpeakFrame(self._phrase))
        await self.push_frame(frame, direction)
