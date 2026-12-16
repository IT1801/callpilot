from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.consent.decision import ConsentStep
from callpilot.conversation.masking import MASK
from callpilot.conversation.models import (
    Call,
    CallStatus,
    ConsentRecord,
    Speaker,
    StepTimings,
    Turn,
)
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.db import create_db_engine, create_tables
from tests.support import FakeClock

TIMINGS = StepTimings(
    listening_ms=120.0, deciding_ms=None, speaking_ms=300.0, network_ms=45.0, total_ms=900.0
)
OTHER_TIMINGS = StepTimings(
    listening_ms=10.0, deciding_ms=250.0, speaking_ms=20.0, network_ms=30.0, total_ms=310.0
)


class Setup:
    def __init__(self, tmp_path):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'recorder.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        self.clock = FakeClock()
        self.audit = AuditTrail(self.engine, self.clock)
        self.events: list[dict] = []
        desk = CallDesk(self.engine, self.clock, self.audit, self.events.append)
        self.call = desk.open_call("cust-aarav")
        self.session = self.call.session
        self.recorder = self.call.recorder

    def stored_call(self) -> Call:
        with Session(self.engine) as db:
            return db.get(Call, self.session.call_id)

    def stored_turns(self) -> list[Turn]:
        with Session(self.engine) as db:
            return list(db.exec(select(Turn).order_by(Turn.id)))


@pytest.fixture
def desk(tmp_path) -> Setup:
    return Setup(tmp_path)


def test_new_call_is_live_at_tier_t0_with_no_consent_decision(desk):
    call = desk.stored_call()

    assert (call.status, call.tier.value, call.consent, call.ended_at) == (
        CallStatus.LIVE,
        "T0",
        None,
        None,
    )


def test_call_ends_as_completed_when_consent_was_agreed(desk):
    desk.recorder.record_consent(ConsentStep.AGREED)

    desk.recorder.finish()

    assert desk.stored_call().status is CallStatus.COMPLETED


def test_call_ends_as_abandoned_when_caller_leaves_before_deciding(desk):
    desk.recorder.finish()

    assert desk.stored_call().status is CallStatus.ABANDONED


@pytest.mark.parametrize("step", [ConsentStep.REFUSED, ConsentStep.REFUSED_AFTER_UNCLEAR])
def test_refused_consent_marks_the_call_consent_refused_immediately(desk, step):
    desk.recorder.record_consent(step)

    call = desk.stored_call()

    assert (call.status, call.consent) == (CallStatus.CONSENT_REFUSED, ConsentRecord.REFUSED)


def test_consent_refused_status_survives_hang_up(desk):
    desk.recorder.record_consent(ConsentStep.REFUSED)

    desk.recorder.finish()

    assert desk.stored_call().status is CallStatus.CONSENT_REFUSED


def test_hang_up_stamps_end_time_once(desk):
    desk.clock.advance(seconds=30)
    desk.recorder.finish()
    first_end = desk.stored_call().ended_at
    desk.clock.advance(seconds=30)

    desk.recorder.finish()

    assert desk.stored_call().ended_at == first_end


def test_turn_offset_is_time_since_call_started(desk):
    desk.clock.advance(seconds=2, milliseconds=500)

    recorded = desk.recorder.record_turn(desk.session, Speaker.AI, "Hello")

    assert recorded.offset_ms == 2500


def test_customer_turn_is_stored_with_speaker_and_text(desk):
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "yes")

    [turn] = desk.stored_turns()

    assert (turn.speaker, turn.text) == (Speaker.CUSTOMER, "yes")


def test_account_number_spoken_by_caller_is_stored_masked(desk):
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "it is 501200004821")

    assert desk.stored_turns()[0].text == "it is XXXX 4821"


def test_caller_words_are_stored_as_mask_while_collecting_verification(desk):
    desk.session.state = CallState.COLLECTING_VERIFICATION

    recorded = desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "14 March 1990")

    assert (desk.stored_turns()[0].text, recorded.text) == (MASK, MASK)


def test_nothing_is_stored_once_recording_is_closed(desk):
    desk.session.close_recording()

    recorded = desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "my secret")

    assert (recorded, desk.stored_turns()) == (None, [])


def test_listeners_are_told_about_new_calls_turns_and_consent(desk):
    desk.recorder.record_turn(desk.session, Speaker.AI, "Hello")
    desk.recorder.record_consent(ConsentStep.AGREED)

    kinds = [event["type"] for event in desk.events]

    assert kinds == ["call.updated", "turn.added", "call.updated"]


def test_agent_reply_to_caller_receives_the_timings(desk):
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "yes")
    desk.recorder.record_turn(desk.session, Speaker.AI, "Thank you.")

    desk.recorder.attach_timings(TIMINGS)

    ai_turn = desk.stored_turns()[1]
    assert (ai_turn.listening_ms, ai_turn.deciding_ms, ai_turn.speaking_ms) == (120.0, None, 300.0)
    assert (ai_turn.network_ms, ai_turn.total_ms) == (45.0, 900.0)


def test_timings_arriving_before_the_reply_is_stored_are_still_attached(desk):
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "yes")
    desk.recorder.attach_timings(TIMINGS)

    desk.recorder.record_turn(desk.session, Speaker.AI, "Thank you.")

    assert desk.stored_turns()[1].total_ms == 900.0


def test_opening_line_and_caller_turns_never_get_timings(desk):
    desk.recorder.record_turn(desk.session, Speaker.AI, "Welcome")
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "yes")
    desk.recorder.record_turn(desk.session, Speaker.AI, "Thank you.")
    desk.recorder.attach_timings(TIMINGS)

    totals = [turn.total_ms for turn in desk.stored_turns()]

    assert totals == [None, None, 900.0]


def test_each_agent_reply_gets_its_own_timings_in_order(desk):
    for caller, agent, timings in (("yes", "Thank you.", TIMINGS), ("hi", "Hello", OTHER_TIMINGS)):
        desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, caller)
        desk.recorder.record_turn(desk.session, Speaker.AI, agent)
        desk.recorder.attach_timings(timings)

    totals = [turn.total_ms for turn in desk.stored_turns() if turn.speaker is Speaker.AI]

    assert totals == [900.0, 310.0]


def test_timing_update_is_announced_to_listeners(desk):
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, "yes")
    desk.recorder.record_turn(desk.session, Speaker.AI, "Thank you.")

    desk.recorder.attach_timings(TIMINGS)

    assert desk.events[-1]["type"] == "turn.timed"


def timings_for(turn_id: int | None, total_ms: float) -> StepTimings:
    return StepTimings(
        listening_ms=1.0,
        deciding_ms=None,
        speaking_ms=2.0,
        network_ms=3.0,
        total_ms=total_ms,
        turn_id=turn_id,
    )


def caller_and_agent_exchange(desk: Setup, caller: str, agent: str) -> None:
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, caller)
    desk.recorder.record_turn(desk.session, Speaker.AI, agent)


def agent_totals(desk: Setup) -> list[float | None]:
    return [t.total_ms for t in desk.stored_turns() if t.speaker is Speaker.AI]


class TestTimingsMatchedByPlaybackTurn:
    def test_timings_go_to_the_reply_that_was_playing_for_that_turn(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_totals(desk) == [111.0]

    def test_reply_that_never_got_a_playback_report_keeps_no_timings(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)
        caller_and_agent_exchange(desk, "hi", "Hello")
        desk.recorder.note_reply_started(2)

        desk.recorder.attach_timings(timings_for(2, 222.0))

        assert agent_totals(desk) == [None, 222.0]

    def test_late_report_for_an_earlier_reply_still_goes_to_that_reply_not_the_latest(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)
        caller_and_agent_exchange(desk, "hi", "Hello")
        desk.recorder.note_reply_started(2)

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_totals(desk) == [111.0, None]

    def test_timings_for_an_unknown_turn_are_ignored(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)
        events_before = len(desk.events)

        desk.recorder.attach_timings(timings_for(99, 999.0))

        assert agent_totals(desk) == [None]
        assert len(desk.events) == events_before

    def test_unknown_turn_report_does_not_use_up_the_pending_reply(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)
        desk.recorder.attach_timings(timings_for(99, 999.0))

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_totals(desk) == [111.0]

    def test_timings_for_a_turn_are_saved_only_once(self, desk):
        caller_and_agent_exchange(desk, "yes", "Thank you.")
        desk.recorder.note_reply_started(1)
        desk.recorder.attach_timings(timings_for(1, 111.0))

        desk.recorder.attach_timings(timings_for(1, 555.0))

        assert agent_totals(desk) == [111.0]

    def test_announcing_a_reply_when_none_is_waiting_changes_nothing(self, desk):
        desk.recorder.note_reply_started(1)

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert desk.stored_turns() == []


def agent_replies(desk: Setup) -> list[tuple[str, float | None]]:
    return [(t.text, t.total_ms) for t in desk.stored_turns() if t.speaker is Speaker.AI]


def caller_says(desk: Setup, text: str = "question") -> None:
    desk.recorder.record_turn(desk.session, Speaker.CUSTOMER, text)


def agent_replies_with(desk: Setup, text: str) -> None:
    desk.recorder.record_turn(desk.session, Speaker.AI, text)


class TestStreamingReplyStartsPlayingBeforeItIsSaved:
    def test_two_rounds_where_playback_starts_before_each_reply_is_saved(self, desk):
        for number, (word, total) in enumerate((("one", 900.0), ("two", 310.0)), start=1):
            caller_says(desk)
            desk.recorder.note_reply_started(number)
            agent_replies_with(desk, f"Reply {word}")
            desk.recorder.attach_timings(timings_for(number, total))

        assert agent_replies(desk) == [("Reply one", 900.0), ("Reply two", 310.0)]

    def test_rounds_can_mix_both_orders(self, desk):
        caller_says(desk)
        agent_replies_with(desk, "Reply one")
        desk.recorder.note_reply_started(1)
        desk.recorder.attach_timings(timings_for(1, 900.0))
        caller_says(desk)
        desk.recorder.note_reply_started(2)
        agent_replies_with(desk, "Reply two")
        desk.recorder.attach_timings(timings_for(2, 310.0))

        assert agent_replies(desk) == [("Reply one", 900.0), ("Reply two", 310.0)]

    def test_timings_are_kept_when_the_reply_is_saved_after_playback_was_reported(self, desk):
        caller_says(desk)
        desk.recorder.note_reply_started(1)

        desk.recorder.attach_timings(timings_for(1, 900.0))
        agent_replies_with(desk, "Reply one")

        assert agent_replies(desk) == [("Reply one", 900.0)]

    def test_playback_still_unmatched_when_the_caller_speaks_again_never_reaches_a_later_reply(
        self, desk
    ):
        caller_says(desk)
        desk.recorder.note_reply_started(1)
        caller_says(desk, "wait")
        agent_replies_with(desk, "Reply two")
        desk.recorder.note_reply_started(2)

        desk.recorder.attach_timings(timings_for(1, 111.0))
        desk.recorder.attach_timings(timings_for(2, 222.0))

        assert agent_replies(desk) == [("Reply two", 222.0)]

    def test_reply_still_waiting_when_the_caller_speaks_again_does_not_take_a_later_playback(
        self, desk
    ):
        caller_says(desk)
        agent_replies_with(desk, "Reply one")
        caller_says(desk, "wait")
        desk.recorder.note_reply_started(1)
        agent_replies_with(desk, "Reply two")

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_replies(desk) == [("Reply one", None), ("Reply two", 111.0)]

    def test_earliest_waiting_playback_is_paired_with_the_reply_when_two_are_waiting(self, desk):
        caller_says(desk)
        desk.recorder.note_reply_started(1)
        desk.recorder.note_reply_started(2)
        agent_replies_with(desk, "Reply one")

        desk.recorder.attach_timings(timings_for(2, 222.0))
        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_replies(desk) == [("Reply one", 111.0)]

    def test_playback_announced_with_nothing_to_pair_does_not_attach_to_the_opening_line(
        self, desk
    ):
        desk.recorder.note_reply_started(1)
        agent_replies_with(desk, "Welcome")

        desk.recorder.attach_timings(timings_for(1, 111.0))

        assert agent_replies(desk) == [("Welcome", None)]


class TestConsentAuditTrail:
    @pytest.mark.parametrize(
        "step", [ConsentStep.AGREED, ConsentStep.REFUSED, ConsentStep.REFUSED_AFTER_UNCLEAR]
    )
    def test_every_consent_decision_is_written_to_the_audit_trail(self, desk, step):
        desk.recorder.record_consent(step)

        [event] = desk.audit.events_for_call(desk.session.call_id)

        assert (event.kind, event.details) == ("consent.decision", {"decision": step.value})

    def test_audit_row_carries_the_ist_time_of_the_decision(self, desk):
        desk.clock.advance(minutes=5)

        desk.recorder.record_consent(ConsentStep.AGREED)

        [event] = desk.audit.events_for_call(desk.session.call_id)
        assert event.occurred_at_ist == "2026-03-02T15:35:00+05:30"

    def test_audit_trail_is_per_call(self, desk):
        other = CallDesk(desk.engine, desk.clock, desk.audit, desk.events.append).open_call(
            "cust-diya"
        )

        other.recorder.record_consent(ConsentStep.REFUSED)

        assert desk.audit.events_for_call(desk.session.call_id) == []

    def test_reasking_does_not_write_a_consent_decision(self, desk):
        desk.session.handle_utterance("hmm what?")

        assert desk.audit.events_for_call(desk.session.call_id) == []


def test_call_duration_is_visible_through_start_and_end_times(desk):
    desk.clock.advance(minutes=2, seconds=14)
    desk.recorder.finish()

    call = desk.stored_call()

    assert call.ended_at - call.started_at.replace(tzinfo=call.ended_at.tzinfo) == timedelta(
        minutes=2, seconds=14
    )
