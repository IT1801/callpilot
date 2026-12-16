import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.consent.script import AFTER_AGREEMENT, AFTER_REFUSAL, CONSENT_REASK, CONSENT_WORDING
from callpilot.conversation.models import Call, Turn
from tests.support import (
    CallSocket,
    demo_call,
    let_pipeline_settle,
    wait_until,
)


def the_only_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def stored_turns(demo_app) -> list[tuple[str, str]]:
    with Session(demo_app.engine) as db:
        return [(t.speaker.value, t.text) for t in db.exec(select(Turn).order_by(Turn.id))]


def consent_audit_rows(demo_app) -> list[AuditEvent]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == "consent.decision")))


def wait_for_call_to_finish(demo_app) -> Call:
    wait_until(lambda: the_only_call(demo_app).ended_at is not None, "the call to be finalised")
    return the_only_call(demo_app)


def test_agent_opens_the_call_with_the_consent_wording_word_for_word(demo_app):
    with demo_call(demo_app) as call:
        assert call.spoken_texts("ai") == [CONSENT_WORDING]
        wait_until(lambda: demo_app.services.tts.spoken_texts, "speech synthesis")
        assert demo_app.services.tts.spoken_texts == [CONSENT_WORDING]


def test_opening_audio_is_streamed_to_the_caller(demo_app):
    with demo_call(demo_app) as call:
        call.wait_for_audio()

        assert call.audio_chunks > 0


def test_every_transcript_line_carries_a_speaker_label(demo_app):
    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)

        assert [line["speaker"] for line in call.transcript] == ["ai", "customer", "ai"]


def test_clear_yes_makes_the_agent_ask_how_it_can_help(demo_app):
    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)

        assert call.spoken_texts("ai")[-1] == AFTER_AGREEMENT
        wait_until(lambda: len(demo_app.services.tts.spoken_texts) == 2, "second utterance")
        assert demo_app.services.tts.spoken_texts[-1] == AFTER_AGREEMENT


def test_agreed_consent_is_stored_and_call_completes_on_hang_up(demo_app):
    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
    finished = wait_for_call_to_finish(demo_app)

    assert (finished.consent.value, finished.status.value) == ("agreed", "Completed")


def test_clear_no_ends_with_connecting_to_a_person_and_marks_consent_refused(demo_app):
    with demo_call(demo_app) as call:
        call.say("no")
        call.wait_for_transcript(3)

        assert call.spoken_texts("ai")[-1] == AFTER_REFUSAL
        wait_until(lambda: the_only_call(demo_app).consent is not None, "consent to be stored")
    assert the_only_call(demo_app).status.value == "Consent refused"


def test_refused_call_keeps_its_consent_refused_status_after_hang_up(demo_app):
    with demo_call(demo_app) as call:
        call.say("no")
        call.wait_for_transcript(3)
    finished = wait_for_call_to_finish(demo_app)

    assert finished.status.value == "Consent refused"


def test_unclear_answer_repeats_the_consent_question_exactly_once(demo_app):
    with demo_call(demo_app) as call:
        call.say("hmm what?")
        call.wait_for_transcript(3)
        wait_until(lambda: len(demo_app.services.tts.spoken_texts) == 2, "re-ask speech")

        assert demo_app.services.tts.spoken_texts == [CONSENT_WORDING, CONSENT_REASK]


def test_yes_after_one_unclear_answer_agrees(demo_app):
    with demo_call(demo_app) as call:
        call.say("hmm what?")
        call.say("yes")
        call.wait_for_transcript(5)

        assert call.spoken_texts("ai") == [CONSENT_WORDING, CONSENT_REASK, AFTER_AGREEMENT]
    assert [row.details["decision"] for row in consent_audit_rows(demo_app)] == ["agreed"]


def test_two_unclear_answers_in_a_row_connect_to_a_person(demo_app):
    with demo_call(demo_app) as call:
        call.say("hmm what?")
        call.say("uh huh")
        call.wait_for_transcript(5)

        assert call.spoken_texts("ai")[-1] == AFTER_REFUSAL
    assert [row.details["decision"] for row in consent_audit_rows(demo_app)] == [
        "refused_after_unclear"
    ]


@pytest.mark.parametrize(
    ("answers", "expected_decision"),
    [
        (["yes"], "agreed"),
        (["no"], "refused"),
        (["hmm", "uh huh"], "refused_after_unclear"),
    ],
)
def test_each_consent_decision_is_audited_with_ist_time(demo_app, answers, expected_decision):
    with demo_call(demo_app) as call:
        for answer in answers:
            call.say(answer)
        call.wait_for_transcript(1 + 2 * len(answers))
    [row] = consent_audit_rows(demo_app)

    assert row.details == {"decision": expected_decision}
    assert row.call_id == the_only_call(demo_app).id
    assert row.occurred_at_ist == "2026-03-02T15:30:00+05:30"


def test_audit_time_follows_the_injected_clock(demo_app):
    with demo_call(demo_app) as call:
        demo_app.clock.advance(hours=1, minutes=15)
        call.say("yes")
        call.wait_for_transcript(3)

    assert consent_audit_rows(demo_app)[0].occurred_at_ist == "2026-03-02T16:45:00+05:30"


def test_language_model_is_never_consulted_while_consent_is_being_asked(demo_app):
    with demo_call(demo_app) as call:
        call.say("hmm what?")
        call.say("no")
        call.wait_for_transcript(5)
        let_pipeline_settle()

        assert demo_app.services.llm.received_contexts == []


def test_after_agreement_questions_reach_the_language_model_and_its_reply_is_transcribed(demo_app):
    with demo_call(demo_app) as call:
        call.say("yes")
        call.say("what is my balance?")
        call.wait_for_transcript(5)

        assert call.spoken_texts("customer") == ["yes", "what is my balance?"]
        assert call.spoken_texts("ai")[-1].startswith("I can't help with that here")
        assert len(demo_app.services.llm.received_contexts) == 1


class TestAfterConsentIsRefused:
    def refuse(self, call: CallSocket) -> None:
        call.say("no")
        call.wait_for_transcript(3)
        let_pipeline_settle()

    def test_caller_audio_no_longer_reaches_speech_recognition(self, demo_app):
        with demo_call(demo_app) as call:
            call.send_audio()
            stt = demo_app.services.stt
            wait_until(lambda: len(stt.audio_chunks) > 0, "audio to reach STT before refusal")
            self.refuse(call)
            heard_before = len(stt.audio_chunks)

            for _ in range(5):
                call.send_audio()
            let_pipeline_settle()

            assert len(stt.audio_chunks) == heard_before

    def test_nothing_the_caller_says_afterwards_is_stored(self, demo_app):
        with demo_app.free_supervisor(), demo_call(demo_app) as call:
            self.refuse(call)
            before = stored_turns(demo_app)

            call.say("my date of birth is 14 March 1990")
            wait_until(
                lambda: "my date of birth is 14 March 1990" in demo_app.services.stt.utterances,
                "speech",
            )
            let_pipeline_settle()

            assert stored_turns(demo_app) == before
            assert all("14 March" not in text for _, text in stored_turns(demo_app))

    def test_nothing_the_caller_says_afterwards_is_echoed_into_the_live_transcript(self, demo_app):
        with demo_app.free_supervisor(), demo_call(demo_app) as call:
            self.refuse(call)

            call.say("my date of birth is 14 March 1990")
            call.wait_for_pong(7)
            let_pipeline_settle()
            call.wait_for_pong(8)

            assert call.spoken_texts("customer") == ["no"]

    def test_agent_says_nothing_more_after_the_handover_line(self, demo_app):
        with demo_app.free_supervisor(), demo_call(demo_app) as call:
            self.refuse(call)

            call.say("hello? anyone?")
            let_pipeline_settle()

            assert demo_app.services.tts.spoken_texts == [CONSENT_WORDING, AFTER_REFUSAL]
            assert demo_app.services.llm.received_contexts == []

    def test_stored_conversation_ends_with_the_handover_line(self, demo_app):
        with demo_call(demo_app) as call:
            call.say("no")
            call.wait_for_transcript(3)
            let_pipeline_settle()

        assert stored_turns(demo_app) == [
            ("ai", CONSENT_WORDING),
            ("customer", "no"),
            ("ai", AFTER_REFUSAL),
        ]

    def test_exactly_one_consent_decision_is_audited(self, demo_app):
        with demo_call(demo_app) as call:
            self.refuse(call)
            call.say("actually yes")
            let_pipeline_settle()

        assert len(consent_audit_rows(demo_app)) == 1


def test_refusal_with_a_curly_apostrophe_connects_to_a_person_and_records_nothing_more(demo_app):
    with demo_call(demo_app) as call:
        call.say("I don\u2019t agree")
        call.wait_for_transcript(3)
        let_pipeline_settle()
        call.say("my date of birth is 14 March 1990")
        let_pipeline_settle()

        assert call.spoken_texts("ai")[-1] == AFTER_REFUSAL
    assert consent_audit_rows(demo_app)[0].details == {"decision": "refused"}
    assert stored_turns(demo_app) == [
        ("ai", CONSENT_WORDING),
        ("customer", "I don\u2019t agree"),
        ("ai", AFTER_REFUSAL),
    ]
    assert demo_app.services.llm.received_contexts == []


def test_hanging_up_before_answering_marks_the_call_abandoned(demo_app):
    with demo_call(demo_app):
        pass
    finished = wait_for_call_to_finish(demo_app)

    assert (finished.status.value, finished.consent) == ("Abandoned", None)


def test_hanging_up_before_answering_writes_no_consent_decision(demo_app):
    with demo_call(demo_app):
        pass
    wait_for_call_to_finish(demo_app)

    assert consent_audit_rows(demo_app) == []


def test_each_call_gets_its_own_call_record_for_the_chosen_customer(demo_app):
    for customer_id in ("cust-aarav", "cust-diya"):
        with demo_call(demo_app, customer_id):
            pass
    with Session(demo_app.engine) as db:
        customers = {call.customer_id for call in db.exec(select(Call))}

    assert customers == {"cust-aarav", "cust-diya"}
