import re

from pipecat.frames.frames import (
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from callpilot.conversation.banned_language import SAFE_REPLY, contains_banned_language
from callpilot.conversation.session import CallSession

SENTENCE = re.compile(r".*?[.!?](?:\s+|$)", re.DOTALL)


class OutboundReplyGuard(FrameProcessor):
    """Holds the model's free reply one sentence at a time, so a banned sentence is never spoken.

    A reply with banned language is dropped, and a fixed safe line is said in its place.
    Inbound calls pass straight through.
    """

    def __init__(self, session: CallSession):
        super().__init__()
        self._session = session
        self._pending = ""
        self._is_dropping_the_rest = False

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if not self._session.is_outbound:
            await self.push_frame(frame, direction)
        elif isinstance(frame, LLMTextFrame):
            await self._hold_text(frame.text, direction)
        elif isinstance(frame, LLMFullResponseEndFrame):
            await self._release_pending(direction)
            await self.push_frame(frame, direction)
            self._reset()
        else:
            if isinstance(frame, (InterruptionFrame, LLMFullResponseStartFrame)):
                self._reset()
            await self.push_frame(frame, direction)

    async def _hold_text(self, text: str, direction: FrameDirection) -> None:
        self._pending += text
        sentences = SENTENCE.findall(self._pending)
        self._pending = self._pending[len("".join(sentences)) :]
        for sentence in sentences:
            await self._pass_or_replace(sentence, direction)

    async def _release_pending(self, direction: FrameDirection) -> None:
        pending, self._pending = self._pending, ""
        if pending:
            await self._pass_or_replace(pending, direction)

    async def _pass_or_replace(self, sentence: str, direction: FrameDirection) -> None:
        if self._is_dropping_the_rest:
            return
        if contains_banned_language(sentence):
            self._is_dropping_the_rest = True
            self._session.note_person_offered()
            await self.push_frame(LLMTextFrame(SAFE_REPLY), direction)
            return
        await self.push_frame(LLMTextFrame(sentence), direction)

    def _reset(self) -> None:
        self._pending = ""
        self._is_dropping_the_rest = False
