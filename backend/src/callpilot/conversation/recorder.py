import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from loguru import logger
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.banking.card_blocks import generate_reference
from callpilot.banking.models import CardBlockReason
from callpilot.clock import Clock, as_utc
from callpilot.consent.decision import ConsentStep
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.handover_flow import HandoverFlow, HandoverServices
from callpilot.conversation.masking import mask_exact_values, mask_turn_text
from callpilot.conversation.models import (
    Call,
    CallDirection,
    CallStatus,
    ConsentRecord,
    RecordedTurn,
    Speaker,
    StepTimings,
    Tier,
    Turn,
)
from callpilot.conversation.outbound import OutboundCall, OutboundEnvironment
from callpilot.conversation.outbound_flow import OutboundFlow
from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.session import CallSession
from callpilot.conversation.silence import SilenceWatch
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import template_narrator
from callpilot.conversation.takeover_flow import TakeoverFlow, TakeoverServices
from callpilot.conversation.tool_types import CardBlockEnvironment, ToolEnvironment
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.escalation.takeover import TakeoverService
from callpilot.messaging.sender import SendText
from callpilot.verification.check import VerificationResult
from callpilot.verification.passcode import PasscodeService

CallEventPublisher = Callable[[dict], None]

FULLY_MASKED_CUSTOMER_STATES = frozenset(
    {CallState.COLLECTING_VERIFICATION, CallState.VERIFICATION_FAILED}
)
STATES_WHERE_SPOKEN_NUMBERS_ARE_MASKED = frozenset({CallState.AWAITING_PASSCODE})


class CallRecorder:
    def __init__(
        self,
        call_id: str,
        engine: Engine,
        clock: Clock,
        audit: AuditTrail,
        publish: CallEventPublisher,
    ):
        self._call_id = call_id
        self._engine = engine
        self._clock = clock
        self._audit = audit
        self._publish = publish
        self._started_at = self._load_call().started_at
        self._is_abandoned = False
        self._customer_spoke_since_last_reply = False
        self._last_customer_turn_id: int | None = None
        self._turns_awaiting_timings: deque[int] = deque()
        self._timings_awaiting_turns: deque[StepTimings] = deque()
        self._playbacks_awaiting_replies: deque[int] = deque()
        self._reply_by_playback_turn: dict[int, int] = {}
        self._timings_by_playback_turn: dict[int, StepTimings] = {}

    def record_turn(
        self, session: CallSession, speaker: Speaker, text: str, action: dict | None = None
    ) -> RecordedTurn | None:
        if session.recording_closed:
            return None
        is_verifying = session.state in FULLY_MASKED_CUSTOMER_STATES
        is_awaiting_passcode = session.state in STATES_WHERE_SPOKEN_NUMBERS_ARE_MASKED
        redacts_numbers = session.verified_caller is None or is_awaiting_passcode
        turn = Turn(
            call_id=self._call_id,
            speaker=speaker,
            text=mask_turn_text(
                text,
                speaker,
                is_verifying,
                redact_verification_values=redacts_numbers,
                is_awaiting_passcode=is_awaiting_passcode,
            ),
            offset_ms=self._offset_ms(),
            action=action,
        )
        turn_id = self._save_turn(turn)
        if speaker is Speaker.CUSTOMER:
            self._last_customer_turn_id = turn_id
        self._queue_for_timings(speaker, turn_id)
        self._publish({"type": "turn.added", "callId": self._call_id})
        return RecordedTurn(turn.speaker, turn.text, turn.offset_ms, action)

    def record_consent(self, step: ConsentStep) -> None:
        refused = step.is_refusal
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            call.consent = ConsentRecord.REFUSED if refused else ConsentRecord.AGREED
            if refused:
                call.status = CallStatus.CONSENT_REFUSED
            db.add(call)
            db.commit()
        self._audit.record("consent.decision", self._call_id, decision=step.value)
        self._publish({"type": "call.updated", "callId": self._call_id})

    def mask_heard_values_in_last_customer_turn(
        self, date_of_birth: date | None, last_four: str | None
    ) -> None:
        if self._last_customer_turn_id is None:
            return
        with Session(self._engine) as db:
            turn = db.get(Turn, self._last_customer_turn_id)
            turn.text = mask_exact_values(turn.text, date_of_birth, last_four)
            db.add(turn)
            db.commit()

    def record_verification(self, result: VerificationResult) -> None:
        outcome = "passed" if result.passed else "failed"
        checked = ",".join(item.value for item in result.items_checked)
        self._audit.record(
            "verification.result", self._call_id, result=outcome, items_checked=checked
        )
        if result.passed:
            self.record_tier(Tier.T1)

    def record_tool_refusal(self, tool_name: str, call_state: str) -> None:
        self._audit.record("tool.refused", self._call_id, tool=tool_name, call_state=call_state)

    def note_reply_started(self, playback_turn_id: int) -> None:
        if self._turns_awaiting_timings:
            self._pair_playback_with_reply(playback_turn_id, self._turns_awaiting_timings.popleft())
        else:
            self._playbacks_awaiting_replies.append(playback_turn_id)

    def attach_timings(self, timings: StepTimings) -> None:
        if timings.turn_id is not None:
            self._attach_to_started_reply(timings)
            return
        if not self._turns_awaiting_timings:
            self._timings_awaiting_turns.append(timings)
            return
        self._save_timings(self._turns_awaiting_timings.popleft(), timings)

    def _attach_to_started_reply(self, timings: StepTimings) -> None:
        reply_id = self._reply_by_playback_turn.pop(timings.turn_id, None)
        if reply_id is None:
            self._timings_by_playback_turn[timings.turn_id] = timings
        else:
            self._save_timings(reply_id, timings)

    def _pair_playback_with_reply(self, playback_turn_id: int, reply_id: int) -> None:
        held = self._timings_by_playback_turn.pop(playback_turn_id, None)
        if held is None:
            self._reply_by_playback_turn[playback_turn_id] = reply_id
        else:
            self._save_timings(reply_id, held)

    def mark_abandoned(self) -> None:
        self._is_abandoned = True

    def mark_completed(self) -> None:
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            call.status = CallStatus.COMPLETED
            db.add(call)
            db.commit()
        self._publish({"type": "call.updated", "callId": self._call_id})

    def finish(self) -> None:
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            if call.ended_at is not None:
                return
            call.ended_at = as_utc(self._clock())
            if call.status == CallStatus.LIVE:
                is_completed = call.consent == ConsentRecord.AGREED and not self._is_abandoned
                call.status = CallStatus.COMPLETED if is_completed else CallStatus.ABANDONED
            db.add(call)
            db.commit()
        logger.info(f"event=call.ended call_id={self._call_id}")
        self._publish({"type": "call.updated", "callId": self._call_id})

    def record_tier(self, tier: Tier) -> None:
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            call.tier = tier
            db.add(call)
            db.commit()
        self._publish({"type": "call.updated", "callId": self._call_id})

    def record_card_block_intent(self, reason: CardBlockReason) -> None:
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            call.card_block_intent = reason
            db.add(call)
            db.commit()

    def _load_call(self) -> Call:
        with Session(self._engine) as db:
            return db.get(Call, self._call_id)

    def _offset_ms(self) -> int:
        elapsed = as_utc(self._clock()) - as_utc(self._started_at)
        return int(elapsed.total_seconds() * 1000)

    def _save_turn(self, turn: Turn) -> int:
        with Session(self._engine) as db:
            db.add(turn)
            db.commit()
            db.refresh(turn)
            return turn.id

    def _queue_for_timings(self, speaker: Speaker, turn_id: int) -> None:
        # Known limit: a rare interruption ordering can attach one turn's timings to the wrong turn.
        if speaker is Speaker.CUSTOMER:
            self._customer_spoke_since_last_reply = True
            self._turns_awaiting_timings.clear()
            self._playbacks_awaiting_replies.clear()
            self._timings_by_playback_turn.clear()
            return
        if not self._customer_spoke_since_last_reply:
            return
        self._customer_spoke_since_last_reply = False
        if self._playbacks_awaiting_replies:
            self._pair_playback_with_reply(self._playbacks_awaiting_replies.popleft(), turn_id)
        elif self._timings_awaiting_turns:
            self._save_timings(turn_id, self._timings_awaiting_turns.popleft())
        else:
            self._turns_awaiting_timings.append(turn_id)

    def _save_timings(self, turn_id: int, timings: StepTimings) -> None:
        with Session(self._engine) as db:
            turn = db.get(Turn, turn_id)
            turn.listening_ms = timings.listening_ms
            turn.deciding_ms = timings.deciding_ms
            turn.speaking_ms = timings.speaking_ms
            turn.network_ms = timings.network_ms
            turn.total_ms = timings.total_ms
            db.add(turn)
            db.commit()
        self._publish({"type": "turn.timed", "callId": self._call_id})


@dataclass(frozen=True)
class OpenCall:
    session: CallSession
    recorder: CallRecorder
    tool_environment: ToolEnvironment
    handover: HandoverFlow
    silence: SilenceWatch
    takeover: TakeoverFlow
    passcode_watch: PasscodeExpiryWatch
    outbound: OutboundFlow | None = None


class CallDesk:
    def __init__(
        self,
        engine: Engine,
        clock: Clock,
        audit: AuditTrail,
        publish: CallEventPublisher,
        handover_services: HandoverServices | None = None,
        takeover_services: TakeoverServices | None = None,
        send_text: SendText | None = None,
        new_reference: Callable[[], str] = generate_reference,
    ):
        self._engine = engine
        self._clock = clock
        self._audit = audit
        self._publish = publish
        self._handover_services = handover_services or HandoverServices(
            EscalationService(engine, audit, publish, clock), template_narrator, lambda: False
        )
        self._send_text = send_text
        self._passcodes = PasscodeService(engine, clock, send_text) if send_text else None
        self._new_reference = new_reference
        self._takeover_services = takeover_services or TakeoverServices(
            TakeoverService(engine, audit, publish), SupervisorPresence(lambda _token: False)
        )

    def open_call(self, customer_id: str) -> OpenCall:
        return self._open(customer_id, None)

    def open_outbound_call(self, customer_id: str, outbound: OutboundCall) -> OpenCall:
        return self._open(customer_id, outbound)

    def _open(self, customer_id: str, outbound: OutboundCall | None) -> OpenCall:
        call_id = uuid.uuid4().hex[:12]
        self._save_new_call(call_id, customer_id, outbound)
        if outbound is not None:
            outbound.link.call_opened(call_id)
        logger.info(f"event=call.started call_id={call_id}")
        self._publish({"type": "call.updated", "callId": call_id})
        recorder = CallRecorder(call_id, self._engine, self._clock, self._audit, self._publish)
        environment = ToolEnvironment(
            self._engine,
            recorder.record_verification,
            recorder.mask_heard_values_in_last_customer_turn,
            recorder.record_tool_refusal,
            self._card_block_environment(call_id, recorder),
            OutboundEnvironment(outbound.link, self._clock) if outbound else None,
        )
        session = CallSession(
            call_id,
            customer_id,
            direction=CallDirection.OUTBOUND if outbound else CallDirection.INBOUND,
            outbound=outbound,
        )
        handover = HandoverFlow(
            session,
            self._engine,
            self._audit,
            self._clock,
            self._handover_services,
            recorder.mark_abandoned,
        )
        takeover = TakeoverFlow(session, recorder, handover, self._clock, self._takeover_services)
        return OpenCall(
            session,
            recorder,
            environment,
            handover,
            SilenceWatch(self._clock),
            takeover,
            PasscodeExpiryWatch(session, environment, self._clock),
            OutboundFlow(session, outbound.link) if outbound else None,
        )

    def _save_new_call(self, call_id: str, customer_id: str, outbound: OutboundCall | None) -> None:
        call = Call(id=call_id, customer_id=customer_id, started_at=as_utc(self._clock()))
        if outbound is not None:
            call.direction = CallDirection.OUTBOUND
            call.campaign_id = outbound.link.campaign_id
        with Session(self._engine) as db:
            db.add(call)
            db.commit()

    def _card_block_environment(
        self, call_id: str, recorder: CallRecorder
    ) -> CardBlockEnvironment | None:
        if self._passcodes is None:
            return None
        records = CardBlockRecords(
            self._audit, call_id, recorder.record_tier, recorder.record_card_block_intent
        )
        return CardBlockEnvironment(
            self._passcodes, records, self._clock, self._send_text, self._new_reference
        )
