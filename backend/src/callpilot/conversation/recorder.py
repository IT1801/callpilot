import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock, as_utc
from callpilot.consent.decision import ConsentStep
from callpilot.conversation.masking import mask_turn_text
from callpilot.conversation.models import (
    Call,
    CallStatus,
    ConsentRecord,
    RecordedTurn,
    Speaker,
    StepTimings,
    Turn,
)
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState

CallEventPublisher = Callable[[dict], None]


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
        self._customer_spoke_since_last_reply = False
        self._turns_awaiting_timings: deque[int] = deque()
        self._timings_awaiting_turns: deque[StepTimings] = deque()
        self._reply_by_playback_turn: dict[int, int] = {}

    def record_turn(self, session: CallSession, speaker: Speaker, text: str) -> RecordedTurn | None:
        if session.recording_closed:
            return None
        is_verifying = session.state is CallState.COLLECTING_VERIFICATION
        turn = Turn(
            call_id=self._call_id,
            speaker=speaker,
            text=mask_turn_text(text, speaker, is_verifying),
            offset_ms=self._offset_ms(),
        )
        turn_id = self._save_turn(turn)
        self._queue_for_timings(speaker, turn_id)
        self._publish({"type": "turn.added", "callId": self._call_id})
        return RecordedTurn(turn.speaker, turn.text, turn.offset_ms)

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

    def note_reply_started(self, playback_turn_id: int) -> None:
        if not self._turns_awaiting_timings:
            return
        self._reply_by_playback_turn[playback_turn_id] = self._turns_awaiting_timings.pop()
        self._turns_awaiting_timings.clear()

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
        if reply_id is not None:
            self._save_timings(reply_id, timings)

    def finish(self) -> None:
        with Session(self._engine) as db:
            call = db.get(Call, self._call_id)
            if call.ended_at is not None:
                return
            call.ended_at = as_utc(self._clock())
            if call.status == CallStatus.LIVE:
                call.status = (
                    CallStatus.COMPLETED
                    if call.consent == ConsentRecord.AGREED
                    else CallStatus.ABANDONED
                )
            db.add(call)
            db.commit()
        self._publish({"type": "call.updated", "callId": self._call_id})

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
        if speaker is Speaker.CUSTOMER:
            self._customer_spoke_since_last_reply = True
            return
        if not self._customer_spoke_since_last_reply:
            return
        self._customer_spoke_since_last_reply = False
        if self._timings_awaiting_turns:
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


class CallDesk:
    def __init__(
        self, engine: Engine, clock: Clock, audit: AuditTrail, publish: CallEventPublisher
    ):
        self._engine = engine
        self._clock = clock
        self._audit = audit
        self._publish = publish

    def open_call(self, customer_id: str) -> OpenCall:
        call_id = uuid.uuid4().hex[:12]
        call = Call(id=call_id, customer_id=customer_id, started_at=as_utc(self._clock()))
        with Session(self._engine) as db:
            db.add(call)
            db.commit()
        self._publish({"type": "call.updated", "callId": call_id})
        recorder = CallRecorder(call_id, self._engine, self._clock, self._audit, self._publish)
        return OpenCall(CallSession(call_id, customer_id), recorder)
