from datetime import datetime

from callpilot.clock import Clock, as_utc
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.card_block_flow import offer_card_to_block
from callpilot.conversation.promise_flow import begin_promise
from callpilot.conversation.session import CallSession, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome
from callpilot.escalation.models import EscalationReason
from callpilot.verification.check import step_up
from callpilot.verification.passcode import PasscodeOutcome
from callpilot.verification.policy import Tier

KEYPAD_ENTRY_TURN_TEXT = "Entered the code on the keypad"


def begin_passcode(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    services = environment.card_block
    issued = services.passcodes.issue(session.call_id, session.verified_caller.customer_id)
    session.await_passcode(issued.expires_at, issued.send_number)
    services.records.passcode_sent(issued.send_number)
    return ToolOutcome.spoken("sending_passcode", lines.SENDING_PASSCODE)


def resend_passcode(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    """Replaces the code with a new one, or sends the caller to a person when none are left."""
    services = environment.card_block
    issued = services.passcodes.resend(session.call_id, session.verified_caller.customer_id)
    if issued is None:
        session.mark_awaiting_human(EscalationReason.UNRESOLVED)
        return ToolOutcome.spoken("no_more_codes", lines.NO_MORE_CODES)
    session.renew_passcode(issued.expires_at, issued.send_number)
    services.records.passcode_sent(issued.send_number)
    return ToolOutcome.spoken("sent_new_code", lines.SENT_NEW_CODE)


def end_verification_over_expired_code(environment: ToolEnvironment, session: CallSession) -> None:
    """The caller turned down a new code and goes to a person: the expiry now ends verification."""
    environment.card_block.records.passcode_result(
        PasscodeOutcome.EXPIRED, session.passcode_send_number, True
    )


def handle_keypad_entry(
    environment: ToolEnvironment, session: CallSession, digits: str
) -> SpeakExact:
    services = environment.card_block
    outcome = services.passcodes.verify(session.call_id, digits)
    if outcome is PasscodeOutcome.EXPIRED:
        return SpeakExact(handle_expired_code(environment, session))
    caller = step_up(session.verified_caller, outcome)
    if caller is None:
        return _fail_closed(environment, session, outcome)
    services.records.passcode_result(outcome, session.passcode_send_number, False)
    session.mark_passcode_passed(caller)
    services.records.tier_reached(Tier.T2)
    if session.is_outbound and session.contact_request is not None:
        session.note_person_offered()
        return SpeakExact(outbound_lines.PERSON_NOW_OR_CALLBACK)
    if session.is_outbound:
        return begin_promise(environment, session)
    return SpeakExact(offer_card_to_block(environment, session))


def handle_expired_code(environment: ToolEnvironment, session: CallSession) -> str:
    """Offers one new code while a send is left; otherwise the call goes to a person."""
    if session.resend_offered:
        return lines.OFFER_NEW_CODE
    services = environment.card_block
    has_resend_left = services.passcodes.has_resend_left(session.call_id)
    services.records.passcode_result(
        PasscodeOutcome.EXPIRED, session.passcode_send_number, not has_resend_left
    )
    if has_resend_left:
        session.offer_resend()
        return lines.OFFER_NEW_CODE
    session.mark_awaiting_human(EscalationReason.PASSCODE_EXPIRED)
    return lines.CODE_EXPIRED_CONNECTING


def _fail_closed(
    environment: ToolEnvironment, session: CallSession, outcome: PasscodeOutcome
) -> SpeakExact:
    environment.card_block.records.passcode_result(outcome, session.passcode_send_number, True)
    session.mark_verification_failed()
    return SpeakExact(lines.COULD_NOT_VERIFY)


class PasscodeExpiryWatch:
    """When the code runs out unused, the caller is offered a new one or sent to a person."""

    def __init__(self, session: CallSession, environment: ToolEnvironment, clock: Clock):
        self._session = session
        self._environment = environment
        self._clock = clock

    def next_action(self) -> SpeakLine | None:
        if not self._is_due():
            return None
        services = self._environment.card_block
        if not services.passcodes.expire_if_due(self._session.call_id):
            return None
        return SpeakLine(handle_expired_code(self._environment, self._session))

    def _is_due(self) -> bool:
        deadline: datetime | None = self._session.passcode_expires_at
        if self._session.state is not CallState.AWAITING_PASSCODE or deadline is None:
            return False
        return as_utc(self._clock()) >= as_utc(deadline)
