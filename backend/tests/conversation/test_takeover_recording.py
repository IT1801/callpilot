"""What is recorded and transcribed around a takeover, especially after the caller refused recording."""

import asyncio

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.handover_flow import HandoverServices
from callpilot.conversation.models import Call, CallStatus, ConsentRecord, Speaker, Turn
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.summary import template_narrator
from callpilot.conversation.takeover_flow import TakeoverServices
from callpilot.db import create_db_engine, create_tables
from callpilot.escalation.models import Escalation, TakeoverEnd
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.escalation.takeover import Supervisor, TakeoverService
from tests.support import FakeClock

PRIYA = Supervisor(1, "Priya Nair")


class Setup:
    """An open call whose escalation can be accepted; the caller's first answer is given by `agree`."""

    def __init__(self, tmp_path):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'takeover-recording.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        self.clock = FakeClock()
        audit = AuditTrail(self.engine, self.clock)
        self.events: list[dict] = []
        presence = SupervisorPresence(lambda _token: True)
        presence.dashboard_open(PRIYA.user_id, "token").__enter__()
        self.takeovers = TakeoverService(self.engine, audit, self.events.append)
        handover_services = HandoverServices(
            EscalationService(self.engine, audit, self.events.append),
            template_narrator,
            presence.has_free_supervisor,
        )
        desk = CallDesk(
            self.engine,
            self.clock,
            audit,
            self.events.append,
            handover_services,
            TakeoverServices(self.takeovers, presence),
        )
        self.call = desk.open_call("cust-aarav")
        self.session = self.call.session

    def refuse_recording(self) -> None:
        """What the voice gate does when the caller says no: log it, say goodbye, stop recording."""
        reply = self.call.session.handle_utterance("no")
        self.call.recorder.record_consent(reply.consent)
        self.call.recorder.record_turn(self.session, Speaker.AI, reply.text)
        self.session.close_recording()

    def agree_to_recording_then_ask_for_a_person(self) -> None:
        reply = self.session.handle_utterance("yes")
        self.call.recorder.record_consent(reply.consent)
        self.call.recorder.record_turn(self.session, Speaker.AI, reply.text)
        self.session.mark_awaiting_human()

    async def accept(self) -> str:
        self.call.handover.start_if_waiting()
        deadline = asyncio.get_running_loop().time() + 5
        while (escalation := self.escalation()) is None:
            assert asyncio.get_running_loop().time() < deadline, "escalation was never created"
            await asyncio.sleep(0.01)
        self.takeovers.accept(escalation.id, PRIYA)
        self.call.takeover.begin(PRIYA, escalation.id)
        return escalation.id

    def escalation(self) -> Escalation | None:
        with Session(self.engine) as db:
            return db.exec(select(Escalation)).first()

    def stored_call(self) -> Call:
        with Session(self.engine) as db:
            return db.get(Call, self.session.call_id)

    def stored_turns(self) -> list[tuple[Speaker, str]]:
        with Session(self.engine) as db:
            return [(t.speaker, t.text) for t in db.exec(select(Turn).order_by(Turn.id))]


@pytest.fixture
def setup(tmp_path) -> Setup:
    return Setup(tmp_path)


@pytest.fixture
async def refused_and_taken_over(setup) -> Setup:
    setup.refuse_recording()
    await setup.accept()
    return setup


# --- the recording reminder ---


async def test_a_consent_refusal_takeover_asks_the_supervisor_to_remind_the_caller(setup):
    setup.refuse_recording()

    assert setup.call.takeover.needs_recording_reminder is True


async def test_a_takeover_after_the_caller_agreed_needs_no_reminder(setup):
    setup.agree_to_recording_then_ask_for_a_person()

    assert setup.call.takeover.needs_recording_reminder is False


# --- the AI portion stays unrecorded; the human portion is recorded ---


async def test_after_a_refusal_the_ai_portion_is_not_recorded_before_the_takeover(setup):
    setup.refuse_recording()

    skipped = setup.call.recorder.record_turn(setup.session, Speaker.AI, "Thank you for waiting.")

    assert skipped is None


async def test_accepting_reopens_recording_so_the_supervisor_is_transcribed(refused_and_taken_over):
    setup = refused_and_taken_over

    turn = setup.call.takeover.record_supervisor_turn("Hello, this is Priya from Nova Bank.")

    assert (turn.speaker, turn.text) == (Speaker.SUPERVISOR, "Hello, this is Priya from Nova Bank.")
    assert setup.stored_turns()[-1] == (Speaker.SUPERVISOR, "Hello, this is Priya from Nova Bank.")


async def test_the_caller_is_transcribed_during_the_takeover_after_a_refusal(
    refused_and_taken_over,
):
    setup = refused_and_taken_over

    setup.call.recorder.record_turn(setup.session, Speaker.CUSTOMER, "I would like to complain.")

    assert setup.stored_turns()[-1] == (Speaker.CUSTOMER, "I would like to complain.")


async def test_undo_closes_recording_again_after_a_refusal(refused_and_taken_over):
    setup = refused_and_taken_over
    setup.call.takeover.undo(PRIYA.user_id)

    skipped = setup.call.recorder.record_turn(setup.session, Speaker.AI, "Still connecting.")

    assert skipped is None
    assert setup.session.recording_closed is True


async def test_a_supervisor_turn_is_not_stored_after_the_takeover_was_undone(
    refused_and_taken_over,
):
    setup = refused_and_taken_over
    setup.call.takeover.undo(PRIYA.user_id)

    assert setup.call.takeover.record_supervisor_turn("Hello?") is None
    assert all(speaker is not Speaker.SUPERVISOR for speaker, _ in setup.stored_turns())


async def test_a_second_takeover_after_an_undo_records_the_supervisor_again(refused_and_taken_over):
    setup = refused_and_taken_over
    setup.call.takeover.undo(PRIYA.user_id)
    setup.takeovers.accept(setup.escalation().id, PRIYA)
    setup.call.takeover.begin(PRIYA, setup.escalation().id)

    setup.call.takeover.record_supervisor_turn("Second try.")

    assert setup.stored_turns()[-1] == (Speaker.SUPERVISOR, "Second try.")


async def test_undo_keeps_recording_open_when_the_caller_had_agreed_to_it(setup):
    setup.agree_to_recording_then_ask_for_a_person()
    await setup.accept()
    setup.call.takeover.undo(PRIYA.user_id)

    recorded = setup.call.recorder.record_turn(setup.session, Speaker.AI, "Still connecting.")

    assert recorded is not None
    assert setup.session.recording_closed is False


async def test_a_supervisor_turn_never_stores_a_full_account_number(refused_and_taken_over):
    setup = refused_and_taken_over

    setup.call.takeover.record_supervisor_turn("Your account is 123456789012 right?")

    [*_, (_, text)] = setup.stored_turns()
    assert "123456789012" not in text
    assert "XXXX 9012" in text


# --- the call ends Completed, consent stays refused ---


async def test_a_call_that_refused_recording_ends_completed_after_a_takeover(
    refused_and_taken_over,
):
    setup = refused_and_taken_over
    assert setup.stored_call().status is CallStatus.CONSENT_REFUSED

    setup.call.takeover.note_ended_by(TakeoverEnd.SUPERVISOR_ENDED)
    setup.call.takeover.settle()
    setup.call.recorder.finish()

    stored = setup.stored_call()
    assert stored.status is CallStatus.COMPLETED
    assert stored.ended_at is not None


async def test_the_consent_decision_stays_refused_after_a_takeover(refused_and_taken_over):
    setup = refused_and_taken_over

    setup.call.takeover.settle()
    setup.call.recorder.finish()

    assert setup.stored_call().consent is ConsentRecord.REFUSED


async def test_a_call_that_agreed_to_recording_also_ends_completed_after_a_takeover(setup):
    setup.agree_to_recording_then_ask_for_a_person()
    await setup.accept()

    setup.call.takeover.settle()
    setup.call.recorder.finish()

    assert setup.stored_call().status is CallStatus.COMPLETED


async def test_settling_a_takeover_tells_the_dashboard_the_call_is_completed(
    refused_and_taken_over,
):
    setup = refused_and_taken_over
    setup.events.clear()

    setup.call.takeover.settle()

    assert {"type": "call.updated", "callId": setup.session.call_id} in setup.events
    assert setup.stored_call().status is CallStatus.COMPLETED
