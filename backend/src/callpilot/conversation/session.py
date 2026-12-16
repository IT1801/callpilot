from dataclasses import dataclass

from callpilot.consent.decision import ConsentStep, classify_answer, next_step
from callpilot.consent.script import AFTER_AGREEMENT, AFTER_REFUSAL, CONSENT_REASK, CONSENT_WORDING
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import ToolSpec, tools_for


@dataclass(frozen=True)
class SpeakExact:
    text: str
    consent: ConsentStep | None = None
    ends_recording: bool = False


@dataclass(frozen=True)
class AskLLM:
    system_prompt: str
    tools: tuple[ToolSpec, ...]


@dataclass(frozen=True)
class Silent:
    pass


Reply = SpeakExact | AskLLM | Silent


@dataclass
class CallSession:
    call_id: str
    customer_id: str
    state: CallState = CallState.CONSENT
    unclear_consent_answers: int = 0
    recording_closed: bool = False

    def opening(self) -> SpeakExact:
        return SpeakExact(CONSENT_WORDING)

    def handle_utterance(self, text: str) -> Reply:
        if self.state is CallState.CONSENT:
            return self._handle_consent_answer(text)
        if self.state is CallState.T0_OPEN:
            return AskLLM(system_prompt_for(self.state), tools_for(self.state))
        return Silent()

    def close_recording(self) -> None:
        self.recording_closed = True

    def _handle_consent_answer(self, text: str) -> SpeakExact:
        step = next_step(classify_answer(text), self.unclear_consent_answers)
        if step is ConsentStep.AGREED:
            self.state = CallState.T0_OPEN
            return SpeakExact(AFTER_AGREEMENT, consent=step)
        if step is ConsentStep.REASK:
            self.unclear_consent_answers += 1
            return SpeakExact(CONSENT_REASK)
        self.state = CallState.AWAITING_HUMAN
        return SpeakExact(AFTER_REFUSAL, consent=step, ends_recording=True)
