from dataclasses import dataclass, field
from datetime import date

from callpilot.banking.verified_caller import VerifiedCallerRef
from callpilot.consent.decision import ConsentStep, classify_answer, next_step
from callpilot.consent.script import AFTER_AGREEMENT, AFTER_REFUSAL, CONSENT_REASK, CONSENT_WORDING
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.states import (
    STATES_EXPECTING_CALLER_SPEECH,
    STATES_WAITING_FOR_A_PERSON,
    CallState,
)
from callpilot.conversation.tools import ToolSpec, tools_for
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Tier

STATES_THAT_TALK_TO_THE_LLM = frozenset(
    {CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION, CallState.T1_VERIFIED}
)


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
    verified_caller: VerifiedCallerRef | None = None
    heard_date_of_birth: date | None = None
    heard_last_four: str | None = None
    refused_tool_calls_this_turn: int = 0
    escalation_reason: EscalationReason | None = None
    agent_actions: list[str] = field(default_factory=list)
    utterances_heard: int = 0
    person_offered_on_utterance: int | None = None
    state_on_hold: CallState = CallState.AWAITING_HUMAN
    recording_closed_on_hold: bool = False

    @property
    def tier(self) -> Tier:
        return Tier.T0 if self.verified_caller is None else Tier.T1

    @property
    def expects_caller_speech(self) -> bool:
        return self.state in STATES_EXPECTING_CALLER_SPEECH

    @property
    def is_waiting_for_a_person(self) -> bool:
        return self.escalation_reason is not None and self.state in STATES_WAITING_FOR_A_PERSON

    def opening(self) -> SpeakExact:
        return SpeakExact(CONSENT_WORDING)

    def handle_utterance(self, text: str) -> Reply:
        self.refused_tool_calls_this_turn = 0
        self.utterances_heard += 1
        if self.state is CallState.CONSENT:
            return self._handle_consent_answer(text)
        if self.state in STATES_THAT_TALK_TO_THE_LLM:
            return self.ask_llm()
        return Silent()

    def ask_llm(self) -> AskLLM:
        return AskLLM(system_prompt_for(self.state), tools_for(self.state))

    def close_recording(self) -> None:
        self.recording_closed = True

    def hand_over_to_supervisor(self) -> None:
        self.state_on_hold = self.state
        self.recording_closed_on_hold = self.recording_closed
        self.state = CallState.HANDED_OVER
        self.recording_closed = False

    def return_to_hold(self) -> None:
        self.state = self.state_on_hold
        self.recording_closed = self.recording_closed_on_hold

    def start_collecting_verification(self) -> None:
        if self.state is CallState.T0_OPEN:
            self.state = CallState.COLLECTING_VERIFICATION

    def hear_verification_items(self, date_of_birth: date | None, last_four: str | None) -> None:
        self.heard_date_of_birth = date_of_birth or self.heard_date_of_birth
        self.heard_last_four = last_four or self.heard_last_four

    def forget_heard_verification_items(self) -> None:
        self.heard_date_of_birth = None
        self.heard_last_four = None

    def mark_verified(self, caller: VerifiedCallerRef) -> None:
        self.verified_caller = caller
        self.state = CallState.T1_VERIFIED
        self.forget_heard_verification_items()

    def mark_verification_failed(self) -> None:
        self.state = CallState.VERIFICATION_FAILED
        self.escalation_reason = EscalationReason.VERIFICATION_FAILED
        self.forget_heard_verification_items()

    def mark_awaiting_human(
        self, reason: EscalationReason = EscalationReason.HUMAN_REQUESTED
    ) -> None:
        self.state = CallState.AWAITING_HUMAN
        self.escalation_reason = reason

    def note_person_offered(self) -> None:
        self.person_offered_on_utterance = self.utterances_heard

    def reason_for_person_requested_now(self) -> EscalationReason:
        offered_last_turn = self.person_offered_on_utterance == self.utterances_heard - 1
        return (
            EscalationReason.UNRESOLVED if offered_last_turn else EscalationReason.HUMAN_REQUESTED
        )

    def note_agent_action(self, tool_name: str) -> None:
        self.agent_actions.append(tool_name)

    def _handle_consent_answer(self, text: str) -> SpeakExact:
        step = next_step(classify_answer(text), self.unclear_consent_answers)
        if step is ConsentStep.AGREED:
            self.state = CallState.T0_OPEN
            return SpeakExact(AFTER_AGREEMENT, consent=step)
        if step is ConsentStep.REASK:
            self.unclear_consent_answers += 1
            return SpeakExact(CONSENT_REASK)
        self.mark_awaiting_human(EscalationReason.CONSENT_REFUSED)
        return SpeakExact(AFTER_REFUSAL, consent=step, ends_recording=True)
