"""Escalation driven through the real demo call WebSocket with a scripted model."""

from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.conversation import lines
from callpilot.conversation.models import Call, Tier
from callpilot.escalation.models import Escalation
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import (
    AARAV_DATE_OF_BIRTH,
    AARAV_LAST_FOUR,
    CallSocket,
    demo_call,
    let_pipeline_settle,
    wait_until,
)

RIGHT_DETAILS = {"date_of_birth": AARAV_DATE_OF_BIRTH, "account_last_four": AARAV_LAST_FOUR}
WRONG_DATE = {"date_of_birth": "1990-01-01", "account_last_four": AARAV_LAST_FOUR}
HOLD_TIMEOUT_SECONDS = 120


def the_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def the_escalation(demo_app) -> Escalation | None:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first()


def audit_rows(demo_app, kind: str) -> list[AuditEvent]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == kind)))


def wait_for_escalation(demo_app) -> Escalation:
    wait_until(lambda: the_escalation(demo_app) is not None, "the escalation to be created")
    return the_escalation(demo_app)


def wait_for_call_to_end(demo_app) -> Call:
    wait_until(lambda: the_call(demo_app).ended_at is not None, "the call to be finalised")
    return the_call(demo_app)


def settle_and_catch_up(call: CallSocket) -> None:
    """Give the call time to act, then read everything the server sent so far (ping/pong barrier)."""
    let_pipeline_settle()
    call.wait_for_pong(1000 + len(call.messages))


def agree_to_recording(call: CallSocket) -> None:
    call.say("yes")
    call.wait_for_transcript(3)


def ask(call: CallSocket, text: str, expect_lines: int) -> None:
    call.say(text)
    call.wait_for_transcript(len(call.transcript) + expect_lines)


# --- the four routes to a person ---


def test_a_caller_who_refuses_recording_gets_a_consent_refused_escalation(demo_app):
    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("no")
        call.wait_for_transcript(3)

        escalation = wait_for_escalation(demo_app)

    assert (escalation.reason.value, escalation.status.value) == ("consent_refused", "waiting")
    assert escalation.customer_id == "cust-aarav"


def test_a_caller_asking_for_a_person_before_verifying_gets_a_human_requested_escalation(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "I want to talk to a person", expect_lines=2)

        escalation = wait_for_escalation(demo_app)

    assert (escalation.reason.value, escalation.tier) == ("human_requested", "T0")
    assert call.spoken_texts("ai")[-1] == lines.CONNECTING_TO_PERSON


def test_a_verified_caller_asking_for_a_person_gets_a_tier_t1_escalation(make_demo_app):
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", RIGHT_DETAILS),
            FakeToolCall("request_human"),
        ]
    )

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details", expect_lines=2)
        ask(call, "put me through to a person", expect_lines=2)

        escalation = wait_for_escalation(demo_app)

    assert (escalation.reason.value, escalation.tier) == ("human_requested", "T1")


def test_a_failed_verification_gets_a_verification_failed_escalation(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details", expect_lines=2)

        escalation = wait_for_escalation(demo_app)

    assert (escalation.reason.value, escalation.tier) == ("verification_failed", "T0")


def test_accepting_the_agents_offer_of_a_person_gets_an_unresolved_escalation(make_demo_app):
    demo_app = make_demo_app(
        llm_replies=[FakeToolCall("decline_out_of_scope"), FakeToolCall("request_human")]
    )

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "can you tell me the weather", expect_lines=2)
        assert call.spoken_texts("ai")[-1] == lines.CANNOT_HELP_OFFER_PERSON
        assert the_escalation(demo_app) is None
        ask(call, "yes please", expect_lines=2)

        escalation = wait_for_escalation(demo_app)

    assert escalation.reason.value == "unresolved"


def test_every_escalation_and_its_reason_is_written_to_the_audit_trail(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        escalation = wait_for_escalation(demo_app)
        wait_until(lambda: audit_rows(demo_app, "escalation.created"), "the audit row")

    [row] = audit_rows(demo_app, "escalation.created")
    assert row.call_id == the_call(demo_app).id
    assert row.details["escalation_id"] == escalation.id
    assert row.details["reason"] == "human_requested"
    assert row.details["reason_text"] == escalation.reason_text


def test_the_agent_only_makes_one_escalation_however_often_the_caller_keeps_talking(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        wait_for_escalation(demo_app)
        call.say("hello? hello?")
        call.say("anyone there")
        let_pipeline_settle()

    with Session(demo_app.engine) as db:
        assert len(db.exec(select(Escalation)).all()) == 1


# --- no supervisor is free ---


def test_with_no_supervisor_free_the_agent_promises_a_callback_and_ends_the_call(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        call.wait_for_transcript(len(call.transcript) + 1)

        assert call.spoken_texts("ai")[-1] == lines.CALLBACK_PROMISE
        finished = wait_for_call_to_end(demo_app)

    assert finished.ended_at is not None


def test_with_no_supervisor_free_the_escalation_is_marked_callback_needed(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=3)
        wait_for_call_to_end(demo_app)

    assert the_escalation(demo_app).status.value == "callback_needed"


def test_with_no_supervisor_free_the_audit_trail_records_the_no_supervisor_free_cause(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=3)
        wait_for_call_to_end(demo_app)

    [row] = audit_rows(demo_app, "escalation.callback_needed")
    assert row.details["cause"] == "no_supervisor_free"
    assert row.details["escalation_id"] == the_escalation(demo_app).id


def test_a_callback_call_the_agent_ended_shows_completed_when_recording_was_agreed(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=3)
        finished = wait_for_call_to_end(demo_app)

    assert finished.status.value == "Completed"


def test_a_consent_refused_callback_call_stays_consent_refused(demo_app):
    with demo_call(demo_app) as call:
        call.say("no")
        call.wait_for_transcript(3)
        finished = wait_for_call_to_end(demo_app)

    assert demo_app.services.tts.spoken_texts[-1] == lines.CALLBACK_PROMISE
    assert finished.status.value == "Consent refused"
    assert the_escalation(demo_app).status.value == "callback_needed"


def test_a_failed_verification_with_no_supervisor_free_ends_with_a_callback_promise(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details", expect_lines=3)
        wait_for_call_to_end(demo_app)

    assert call.spoken_texts("ai")[-2:] == [lines.COULD_NOT_VERIFY, lines.CALLBACK_PROMISE]
    assert the_escalation(demo_app).status.value == "callback_needed"


# --- supervisors free, nobody accepts ---


def hold_for_a_person(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])
    return demo_app


def test_a_caller_on_hold_is_still_waiting_one_second_before_two_minutes(make_demo_app):
    demo_app = hold_for_a_person(make_demo_app)

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        wait_for_escalation(demo_app)

        demo_app.clock.advance(seconds=HOLD_TIMEOUT_SECONDS - 1)
        settle_and_catch_up(call)

        assert lines.CALLBACK_PROMISE not in call.spoken_texts("ai")
        assert the_escalation(demo_app).status.value == "waiting"
        assert audit_rows(demo_app, "escalation.callback_needed") == []


def test_at_two_minutes_with_no_accept_the_call_follows_the_callback_path(make_demo_app):
    demo_app = hold_for_a_person(make_demo_app)

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        wait_for_escalation(demo_app)

        demo_app.clock.advance(seconds=HOLD_TIMEOUT_SECONDS)
        call.wait_for_transcript(len(call.transcript) + 1)

        assert call.spoken_texts("ai")[-1] == lines.CALLBACK_PROMISE
        finished = wait_for_call_to_end(demo_app)

    assert the_escalation(demo_app).status.value == "callback_needed"
    assert [r.details["cause"] for r in audit_rows(demo_app, "escalation.callback_needed")] == [
        "timed_out"
    ]
    assert finished.status.value == "Completed"


# --- the caller leaves while waiting ---


def test_a_caller_who_hangs_up_while_waiting_leaves_a_callback_needed_escalation(make_demo_app):
    demo_app = hold_for_a_person(make_demo_app)

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        wait_for_escalation(demo_app)
    finished = wait_for_call_to_end(demo_app)

    assert the_escalation(demo_app).status.value == "callback_needed"
    assert finished.status.value == "Abandoned"
    [row] = audit_rows(demo_app, "escalation.callback_needed")
    assert row.details["cause"] == "caller_left"


def test_a_consent_refusing_caller_who_hangs_up_while_waiting_stays_consent_refused(demo_app):
    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("no")
        call.wait_for_transcript(3)
        wait_for_escalation(demo_app)
    finished = wait_for_call_to_end(demo_app)

    assert finished.status.value == "Consent refused"
    assert the_escalation(demo_app).status.value == "callback_needed"


# --- silence ---


def let_the_agent_finish_speaking(call: CallSocket) -> None:
    call.wait_for_audio()
    let_pipeline_settle()


def test_ten_seconds_of_silence_makes_the_agent_ask_if_the_caller_is_still_there(demo_app):
    with demo_call(demo_app) as call:
        let_the_agent_finish_speaking(call)

        demo_app.clock.advance(seconds=10)
        call.wait_for_transcript(2)

    assert call.spoken_texts("ai")[-1] == lines.ARE_YOU_STILL_THERE


def test_nine_seconds_of_silence_is_not_enough_to_prompt_the_caller(demo_app):
    with demo_call(demo_app) as call:
        let_the_agent_finish_speaking(call)

        demo_app.clock.advance(seconds=9)
        settle_and_catch_up(call)

        assert call.spoken_texts("ai") == [call.transcript[0]["text"]]


def test_ten_more_seconds_of_silence_ends_the_call_and_marks_it_abandoned(demo_app):
    with demo_call(demo_app) as call:
        let_the_agent_finish_speaking(call)
        demo_app.clock.advance(seconds=10)
        call.wait_for_transcript(2)
        let_the_agent_finish_speaking(call)

        demo_app.clock.advance(seconds=10)
        call.wait_for_transcript(3)
        finished = wait_for_call_to_end(demo_app)

    assert call.spoken_texts("ai")[-1] == lines.SILENCE_GOODBYE
    assert finished.status.value == "Abandoned"


def test_a_caller_who_answers_the_question_is_not_hung_up_on(make_demo_app):
    demo_app = make_demo_app(llm_replies=["Happy to help. What would you like to know?"])

    with demo_call(demo_app) as call:
        let_the_agent_finish_speaking(call)
        demo_app.clock.advance(seconds=10)
        call.wait_for_transcript(2)
        let_the_agent_finish_speaking(call)

        call.say("yes")
        call.wait_for_transcript(4)
        let_the_agent_finish_speaking(call)
        demo_app.clock.advance(seconds=10)
        settle_and_catch_up(call)

        assert lines.SILENCE_GOODBYE not in call.spoken_texts("ai")


def test_a_caller_on_hold_is_never_asked_if_they_are_still_there(make_demo_app):
    demo_app = hold_for_a_person(make_demo_app)

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "a person please", expect_lines=2)
        wait_for_escalation(demo_app)
        let_the_agent_finish_speaking(call)

        demo_app.clock.advance(seconds=HOLD_TIMEOUT_SECONDS - 5)
        settle_and_catch_up(call)

        assert lines.ARE_YOU_STILL_THERE not in call.spoken_texts("ai")
        assert lines.SILENCE_GOODBYE not in call.spoken_texts("ai")
        assert the_call(demo_app).ended_at is None


def test_a_caller_who_failed_verification_and_waits_is_never_prompted(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details", expect_lines=2)
        wait_for_escalation(demo_app)
        let_the_agent_finish_speaking(call)

        demo_app.clock.advance(seconds=60)
        settle_and_catch_up(call)

        assert lines.ARE_YOU_STILL_THERE not in call.spoken_texts("ai")


def test_a_call_that_never_escalated_leaves_tier_and_status_untouched(make_demo_app):
    demo_app = make_demo_app(llm_replies=["Hello."])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
    finished = wait_for_call_to_end(demo_app)

    assert the_escalation(demo_app) is None
    assert (finished.status.value, finished.tier) == ("Completed", Tier.T0)
