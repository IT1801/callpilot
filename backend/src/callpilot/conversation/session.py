import re
from dataclasses import dataclass, field
from datetime import date, datetime

from callpilot.banking.models import CardBlockReason
from callpilot.banking.verified_caller import VerifiedCallerRef
from callpilot.consent.decision import ConsentStep, classify_answer, next_step
from callpilot.consent.script import (
    AFTER_AGREEMENT,
    AFTER_REFUSAL,
    CONSENT_REASK,
    CONSENT_WORDING,
    DISCLOSURE_AND_CONSENT_QUESTION,
    OUTBOUND_GREETING,
)
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.call_purpose import asks_why_we_are_calling
from callpilot.conversation.card_block import CardBlockRequest, spoken_reference
from callpilot.conversation.confirmation import (
    Confirmation,
    asks_to_repeat,
    classify_card_block_confirmation,
    classify_confirmation,
    classify_promise_confirmation,
)
from callpilot.conversation.contact_requests import asks_for_a_callback, explicit_contact_request
from callpilot.conversation.every_card_confirmation import is_clear_yes_to_every_card
from callpilot.conversation.masking import contains_spoken_number_run
from callpilot.conversation.models import CallDirection
from callpilot.conversation.outbound import ContactRequestKind, OutboundCall
from callpilot.conversation.outbound_prompts import outbound_system_prompt_for
from callpilot.conversation.outbound_tools import outbound_tools_for
from callpilot.conversation.promise import OverdueFacts, PromiseDraft, PromiseRequest
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.resend_request import (
    asks_for_a_new_code,
    asks_for_a_person,
    asks_for_a_person_outright,
)
from callpilot.conversation.state_machine import IllegalTransition, move
from callpilot.conversation.states import (
    STATES_EXPECTING_CALLER_SPEECH,
    STATES_WAITING_FOR_A_PERSON,
    CallState,
)
from callpilot.conversation.tools import ToolSpec, tools_for
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Action, Tier

STATES_THAT_TALK_TO_THE_LLM = frozenset(
    {
        CallState.T0_OPEN,
        CallState.COLLECTING_VERIFICATION,
        CallState.T1_VERIFIED,
        CallState.AWAITING_PASSCODE,
        CallState.T2_VERIFIED,
        CallState.RIGHT_PARTY_CHECK,
    }
)
MAX_RIGHT_PARTY_TURNS = 2
STATES_AFTER_THE_RIGHT_PARTY_CHECK = frozenset(
    {
        CallState.COLLECTING_VERIFICATION,
        CallState.AWAITING_PASSCODE,
        CallState.T2_VERIFIED,
        CallState.CONFIRMING_PROMISE,
    }
)
STATES_BEFORE_THE_LOAN_MAY_BE_MENTIONED = frozenset(
    {CallState.RIGHT_PARTY_CHECK, CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE}
)


def _inbound_prompt(session: "CallSession") -> str:
    return system_prompt_for(session.state)


def _inbound_tools(session: "CallSession") -> tuple[ToolSpec, ...]:
    return tools_for(session.state, has_card_block_request=session.card_block is not None)


def _outbound_prompt(session: "CallSession") -> str:
    first_name = session.outbound.first_name if session.outbound else "the caller"
    return outbound_system_prompt_for(
        session.state, first_name, session.promise, session.contact_request is not None
    )


def _outbound_tools(session: "CallSession") -> tuple[ToolSpec, ...]:
    return outbound_tools_for(session.state, session.contact_request is not None)


SYSTEM_PROMPT_FOR_FLOW = {
    CallDirection.INBOUND: _inbound_prompt,
    CallDirection.OUTBOUND: _outbound_prompt,
}
TOOLS_FOR_FLOW = {CallDirection.INBOUND: _inbound_tools, CallDirection.OUTBOUND: _outbound_tools}


def _says_now(text: str) -> bool:
    return re.search(r"\bnow\b", text, re.IGNORECASE) is not None


@dataclass(frozen=True)
class SpeakExact:
    text: str
    consent: ConsentStep | None = None
    ends_recording: bool = False
    action: dict | None = None
    ends_call: bool = False


@dataclass(frozen=True)
class RunCodeAction:
    """The caller said yes: code, not the model, carries out this action."""

    action: Action


@dataclass(frozen=True)
class AskLLM:
    system_prompt: str
    tools: tuple[ToolSpec, ...]


@dataclass(frozen=True)
class Silent:
    pass


Reply = SpeakExact | AskLLM | Silent | RunCodeAction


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
    card_block: CardBlockRequest | None = None
    passcode_expires_at: datetime | None = None
    passcode_send_number: int = 0
    resend_offered: bool = False
    direction: CallDirection = CallDirection.INBOUND
    outbound: OutboundCall | None = None
    promise: PromiseRequest | None = None
    right_party_turns: int = 0
    right_party_reasked: bool = False
    last_caller_text: str = ""
    contact_request: ContactRequestKind | None = None
    heard_contact_request: ContactRequestKind | None = None
    callback_requested: bool = False

    @property
    def is_outbound(self) -> bool:
        return self.direction is CallDirection.OUTBOUND

    @property
    def tier(self) -> Tier:
        return Tier.T0 if self.verified_caller is None else Tier(self.verified_caller.tier)

    @property
    def expects_caller_speech(self) -> bool:
        return self.state in STATES_EXPECTING_CALLER_SPEECH or self.is_answering_resend_offer

    @property
    def is_answering_resend_offer(self) -> bool:
        return self.state is CallState.AWAITING_PASSCODE and self.resend_offered

    @property
    def is_waiting_for_a_code(self) -> bool:
        return self.state is CallState.AWAITING_PASSCODE and not self.resend_offered

    @property
    def is_wrapping_up(self) -> bool:
        return self.state is CallState.WRAPPING_UP

    @property
    def needs_step_up(self) -> bool:
        return self.card_block is not None or self.is_outbound

    @property
    def is_waiting_for_a_person(self) -> bool:
        return self.escalation_reason is not None and self.state in STATES_WAITING_FOR_A_PERSON

    def opening(self) -> SpeakExact:
        if self.is_outbound:
            return SpeakExact(OUTBOUND_GREETING + DISCLOSURE_AND_CONSENT_QUESTION)
        return SpeakExact(CONSENT_WORDING)

    def handle_utterance(self, text: str) -> Reply:
        self.refused_tool_calls_this_turn = 0
        self.utterances_heard += 1
        self.last_caller_text = text
        if self.state is CallState.CONSENT:
            return self._handle_consent_answer(text)
        if self.is_outbound:
            reply = self._handle_contact_request_or_offer_answer(text)
            if reply is not None:
                return reply
        if self.state is CallState.CONFIRMING_CARD_BLOCK:
            return self._handle_block_confirmation(text)
        if self.state is CallState.CONFIRMING_PROMISE:
            return self._handle_promise_confirmation(text)
        if self.state is CallState.RIGHT_PARTY_CHECK and self._has_used_up_right_party_turns():
            return RunCodeAction(Action.ANSWER_RIGHT_PARTY)
        if self._is_asking_why_before_the_passcode(text):
            return SpeakExact(outbound_lines.share_once_confirmed(self.outbound.first_name))
        if self.is_answering_resend_offer:
            return self._handle_resend_answer(text)
        if self.state is CallState.AWAITING_PASSCODE and contains_spoken_number_run(text):
            return SpeakExact(lines.USE_THE_KEYPAD)
        if self.is_answering_fraud_review_offer:
            reply = self._handle_fraud_review_answer(text)
            if reply is not None:
                return reply
        if self._is_asking_for_the_reference_again(text):
            return self._repeat_reference()
        if self.state in STATES_THAT_TALK_TO_THE_LLM:
            return self.ask_llm()
        return Silent()

    def offered_tools(self) -> tuple[ToolSpec, ...]:
        return TOOLS_FOR_FLOW[self.direction](self)

    def ask_llm(self) -> AskLLM:
        return AskLLM(SYSTEM_PROMPT_FOR_FLOW[self.direction](self), self.offered_tools())

    def close_recording(self) -> None:
        self.recording_closed = True

    def hand_over_to_supervisor(self) -> None:
        state_before, recording_closed_before = self.state, self.recording_closed
        move(self, CallState.HANDED_OVER)
        self.state_on_hold = state_before
        self.recording_closed_on_hold = recording_closed_before
        self.recording_closed = False

    def return_to_hold(self) -> None:
        if self.state is not CallState.HANDED_OVER:
            raise IllegalTransition(self.state, self.state_on_hold)
        move(self, self.state_on_hold)
        self.recording_closed = self.recording_closed_on_hold

    def start_collecting_verification(self) -> None:
        if self.state is CallState.T0_OPEN:
            move(self, CallState.COLLECTING_VERIFICATION)

    def hear_verification_items(self, date_of_birth: date | None, last_four: str | None) -> None:
        self.heard_date_of_birth = date_of_birth or self.heard_date_of_birth
        self.heard_last_four = last_four or self.heard_last_four

    def forget_heard_verification_items(self) -> None:
        self.heard_date_of_birth = None
        self.heard_last_four = None

    def mark_verified(self, caller: VerifiedCallerRef) -> None:
        if not self.is_outbound:
            move(self, CallState.T1_VERIFIED)
        self.verified_caller = caller
        self.forget_heard_verification_items()

    def mark_verification_failed(self) -> None:
        move(self, CallState.VERIFICATION_FAILED)
        self.escalation_reason = EscalationReason.VERIFICATION_FAILED
        self.passcode_expires_at = None
        self.forget_heard_verification_items()

    def mark_awaiting_human(
        self, reason: EscalationReason = EscalationReason.HUMAN_REQUESTED
    ) -> None:
        move(self, CallState.AWAITING_HUMAN)
        self.escalation_reason = reason

    def request_card_block(self, reason: CardBlockReason) -> None:
        self.card_block = CardBlockRequest(reason)

    def await_passcode(self, expires_at: datetime, send_number: int) -> None:
        move(self, CallState.AWAITING_PASSCODE)
        self.passcode_expires_at = expires_at
        self.passcode_send_number = send_number

    def offer_resend(self) -> None:
        self.resend_offered = True
        self.passcode_expires_at = None

    def renew_passcode(self, expires_at: datetime, send_number: int) -> None:
        self.resend_offered = False
        self.passcode_expires_at = expires_at
        self.passcode_send_number = send_number

    def mark_passcode_passed(self, caller: VerifiedCallerRef) -> None:
        move(self, CallState.T2_VERIFIED)
        self.verified_caller = caller
        self.passcode_expires_at = None

    def confirm_card_block(self, card_ids: tuple[str, ...], card_label: str) -> None:
        move(self, CallState.CONFIRMING_CARD_BLOCK)
        self.card_block.card_ids = card_ids
        self.card_block.card_label = card_label
        self.card_block.unclear_confirmations = 0

    def mark_card_block_done(self, reference: str | None = None) -> None:
        move(self, CallState.T2_VERIFIED)
        if reference is not None:
            self.card_block.reference = reference

    def begin_promise(self, facts: OverdueFacts, today: date) -> None:
        self.promise = PromiseRequest(facts, today)

    def confirm_promise(self, draft: PromiseDraft) -> None:
        move(self, CallState.CONFIRMING_PROMISE)
        self.promise.draft = draft
        self.promise.unclear_confirmations = 0

    def mark_promise_declined(self) -> None:
        move(self, CallState.T2_VERIFIED)

    def wrap_up(self) -> None:
        if not self.is_wrapping_up:
            move(self, CallState.WRAPPING_UP)

    def offer_fraud_review(self) -> None:
        self.card_block.fraud_review_offered_on_utterance = self.utterances_heard

    @property
    def is_answering_fraud_review_offer(self) -> bool:
        request = self.card_block
        if self.state is not CallState.T2_VERIFIED or request is None:
            return False
        return request.fraud_review_offered_on_utterance == self.utterances_heard - 1

    def note_person_offered(self) -> None:
        self.person_offered_on_utterance = self.utterances_heard

    def reason_for_person_requested_now(self) -> EscalationReason:
        offered_last_turn = self.person_offered_on_utterance == self.utterances_heard - 1
        return (
            EscalationReason.UNRESOLVED if offered_last_turn else EscalationReason.HUMAN_REQUESTED
        )

    def note_agent_action(self, tool_name: str) -> None:
        self.agent_actions.append(tool_name)

    def _handle_block_confirmation(self, text: str) -> Reply:
        request = self.card_block
        if asks_for_a_person_outright(text):
            return RunCodeAction(Action.REQUEST_HUMAN)
        answer = self._block_confirmation_answer(text)
        if answer is Confirmation.YES:
            return RunCodeAction(Action.BLOCK_CARD)
        if answer is Confirmation.UNCLEAR and request.unclear_confirmations == 0:
            request.unclear_confirmations += 1
            return SpeakExact(
                lines.confirm_card_to_block_again(
                    request.card_label, len(request.card_ids) > 1, len(request.card_ids)
                )
            )
        self.mark_card_block_done()
        return SpeakExact(lines.NOTHING_BLOCKED)

    def _block_confirmation_answer(self, text: str) -> Confirmation:
        answer = classify_card_block_confirmation(text)
        if len(self.card_block.card_ids) <= 1:
            return answer
        if is_clear_yes_to_every_card(text):
            return Confirmation.YES
        return Confirmation.NO if answer is Confirmation.NO else Confirmation.UNCLEAR

    @property
    def is_answering_contact_offer(self) -> bool:
        return (
            self.contact_request is not None
            and self.person_offered_on_utterance == self.utterances_heard - 1
        )

    @property
    def contact_escalation_reason(self) -> EscalationReason:
        return EscalationReason(self.contact_request.value)

    def note_contact_request(self, kind: ContactRequestKind) -> None:
        if self.contact_request is None:
            self.contact_request = kind
            self.escalation_reason = EscalationReason(kind.value)
        self.note_person_offered()

    def request_callback(self) -> None:
        self.callback_requested = True
        self.mark_awaiting_human(self.contact_escalation_reason)

    def _handle_contact_request_or_offer_answer(self, text: str) -> Reply | None:
        """A new dispute or stop request is recorded first, even in the turn that answers the offer."""
        if self.state in STATES_AFTER_THE_RIGHT_PARTY_CHECK:
            self.heard_contact_request = explicit_contact_request(text)
            if self.heard_contact_request is not None:
                return RunCodeAction(Action.RECORD_CONTACT_REQUEST)
        if self.is_answering_contact_offer:
            return self._handle_contact_offer_answer(text)
        return None

    def _handle_contact_offer_answer(self, text: str) -> Reply | None:
        answer = classify_confirmation(text)
        if asks_for_a_callback(text) or answer is Confirmation.NO:
            return RunCodeAction(Action.LEAVE_CALLBACK)
        if answer is Confirmation.YES or asks_for_a_person_outright(text) or _says_now(text):
            return RunCodeAction(Action.REQUEST_HUMAN)
        return None

    def _is_asking_why_before_the_passcode(self, text: str) -> bool:
        is_before_passcode = self.state in STATES_BEFORE_THE_LOAN_MAY_BE_MENTIONED
        return self.is_outbound and is_before_passcode and asks_why_we_are_calling(text)

    def _has_used_up_right_party_turns(self) -> bool:
        self.right_party_turns += 1
        return self.right_party_turns > MAX_RIGHT_PARTY_TURNS

    def _handle_promise_confirmation(self, text: str) -> Reply:
        promise = self.promise
        if asks_for_a_person_outright(text):
            return RunCodeAction(Action.REQUEST_HUMAN)
        answer = classify_promise_confirmation(text)
        if answer is Confirmation.YES:
            return RunCodeAction(Action.RECORD_PROMISE)
        if answer is Confirmation.UNCLEAR and promise.unclear_confirmations == 0:
            promise.unclear_confirmations += 1
            draft = promise.draft
            return SpeakExact(
                outbound_lines.promise_read_back_again(draft.amount_rupees, draft.promised_for)
            )
        if promise.readback_refusals == 0:
            return self._ask_for_the_promise_again()
        return RunCodeAction(Action.DECLINE_TO_PROMISE)

    def _ask_for_the_promise_again(self) -> SpeakExact:
        """A no (or a second unclear answer) at the read-back: nothing recorded, ask once more."""
        self.promise.readback_refusals += 1
        self.promise.draft = None
        self.mark_promise_declined()
        return SpeakExact(outbound_lines.READBACK_REFUSED_ASK_AGAIN)

    def _handle_fraud_review_answer(self, text: str) -> Reply | None:
        answer = classify_confirmation(text)
        if answer is Confirmation.YES:
            return RunCodeAction(Action.REQUEST_HUMAN)
        if answer is Confirmation.NO:
            return SpeakExact(lines.FRAUD_REVIEW_DECLINED)
        return None

    def _handle_resend_answer(self, text: str) -> Reply:
        if asks_for_a_person(text):
            return RunCodeAction(Action.REQUEST_HUMAN)
        if asks_for_a_new_code(text):
            return RunCodeAction(Action.RESEND_PASSCODE)
        if contains_spoken_number_run(text):
            return SpeakExact(lines.OFFER_NEW_CODE)
        answer = classify_confirmation(text)
        if answer is Confirmation.YES:
            return RunCodeAction(Action.RESEND_PASSCODE)
        if answer is Confirmation.NO:
            return RunCodeAction(Action.REQUEST_HUMAN)
        return self.ask_llm()

    def _is_asking_for_the_reference_again(self, text: str) -> bool:
        request = self.card_block
        if self.state is not CallState.T2_VERIFIED or request is None:
            return False
        has_reference_to_repeat = request.reference is not None and request.reference_repeats == 0
        return has_reference_to_repeat and asks_to_repeat(text)

    def _repeat_reference(self) -> SpeakExact:
        self.card_block.reference_repeats += 1
        return SpeakExact(lines.reference_again(spoken_reference(self.card_block.reference)))

    def _handle_consent_answer(self, text: str) -> SpeakExact:
        step = next_step(classify_answer(text), self.unclear_consent_answers)
        if step is ConsentStep.AGREED:
            return self._agree_to_recording(step)
        if step is ConsentStep.REASK:
            self.unclear_consent_answers += 1
            return SpeakExact(CONSENT_REASK)
        self.mark_awaiting_human(EscalationReason.CONSENT_REFUSED)
        return SpeakExact(AFTER_REFUSAL, consent=step, ends_recording=True)

    def _agree_to_recording(self, step: ConsentStep) -> SpeakExact:
        if self.is_outbound:
            move(self, CallState.RIGHT_PARTY_CHECK)
            return SpeakExact(
                outbound_lines.may_i_speak_with(self.outbound.first_name), consent=step
            )
        move(self, CallState.T0_OPEN)
        return SpeakExact(AFTER_AGREEMENT, consent=step)
