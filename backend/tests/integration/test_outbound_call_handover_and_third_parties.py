"""Outbound calls: nothing is left with a third party, failed checks and requests reach a person."""

import pytest
from sqlmodel import Session, select

from callpilot.collections.contact_rules import SkipReason
from callpilot.collections.models import CampaignStatus, FinalState
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    OVERDUE_STATEMENT_START,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    attempts,
    audit_rows,
    borrowers,
    campaign_status,
    create_campaign,
    outbox_bodies,
    reminder_call,
    start_run,
    wait_for_run_to_end,
    wait_for_the_attempt_to_settle,
)
from tests.support import wait_until

DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
NOT_VERIFIED = "Not verified: don't discuss the loan"


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app(llm_brain=demo_reply)
    app.clock.now = TODAY_AT_TEN_UTC
    return app


def escalations(demo) -> list[Escalation]:
    with Session(demo.engine) as db:
        return list(db.exec(select(Escalation)))


def the_escalation(demo) -> Escalation:
    wait_until(lambda: escalations(demo), "the escalation to be created")
    return escalations(demo)[0]


def packet_of(demo) -> dict:
    the_escalation(demo)
    demo.sign_in()
    [card] = demo.client.get("/api/escalations").json()
    return demo.client.get(f"/api/escalations/{card['id']}").json()["handoverSummary"]["outbound"]


def outcome_of(demo) -> tuple[AttemptOutcome, OutcomeDetail | None]:
    attempt = wait_for_the_attempt_to_settle(demo)
    return attempt.outcome, attempt.detail


# --- nothing is left with a third party ---

THIRD_PARTY_ANSWERS = {
    "not available": ("she's out right now", outbound_lines.NOT_AVAILABLE_GOODBYE),
    "a relative": ("I'm his wife", outbound_lines.NOT_AVAILABLE_GOODBYE),
    "a wrong number": ("wrong number", outbound_lines.WRONG_NUMBER_APOLOGY),
}


@pytest.mark.parametrize("who", list(THIRD_PARTY_ANSWERS))
def test_a_third_party_hears_only_the_opening_the_question_and_a_goodbye(demo, who):
    answer, goodbye = THIRD_PARTY_ANSWERS[who]

    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        reminder.say(answer)
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines()[1:] == ["Thank you. May I speak with Aarav?", goodbye]
    assert demo.services.tts.spoken_texts[1:] == ["Thank you. May I speak with Aarav?", goodbye]


@pytest.mark.parametrize("who", list(THIRD_PARTY_ANSWERS))
def test_no_message_no_text_no_callback_and_no_escalation_is_left_for_a_third_party(demo, who):
    answer, _ = THIRD_PARTY_ANSWERS[who]

    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        reminder.say(answer)
        reminder.wait_for_the_server_to_hang_up()

    assert outbox_bodies(demo) == []
    assert escalations(demo) == []
    assert audit_rows(demo, "verification.result") == []
    assert audit_rows(demo, "escalation.created") == []


def test_a_third_party_asking_what_it_is_about_is_not_told_and_still_gets_no_message(demo):
    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        reminder.say("I'm his brother, what is this call about")
        deferral = reminder.ai_lines()[-1]
        reminder.say("he's not here")
        reminder.wait_for_the_server_to_hang_up()

    assert deferral == "I can share that once I've confirmed I'm speaking with Aarav."
    assert reminder.ai_lines()[-1] == outbound_lines.NOT_AVAILABLE_GOODBYE
    assert not any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())
    assert outbox_bodies(demo) == []
    assert escalations(demo) == []


# --- a wrong number is not dialled again ---


def test_a_wrong_number_borrower_is_skipped_by_every_later_run_of_that_campaign(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    ring = aarav_phone.wait_for_ring()
    with aarav_phone.answer(ring) as call:
        call.wait_for_transcript(1)
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("wrong number")
        call.wait_for_transcript(5)
    wait_for_run_to_end(demo, campaign_id)
    assert campaign_status(demo, campaign_id) == CampaignStatus.READY.value
    before = len(attempts(demo))

    demo.clock.advance(days=2)
    demo.sign_in()
    assert start_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)

    aarav, _diya = borrowers(demo, campaign_id)
    assert aarav.final_state is FinalState.WRONG_NUMBER
    assert aarav.last_skip_reason == SkipReason.FINAL_OUTCOME
    assert [a.customer_id for a in attempts(demo)[before:]] == ["cust-diya"]
    assert len(aarav_phone.rings) == 1
    aarav_phone.close()


# --- failed checks go to a person without telling what failed ---


def test_a_failed_check_connects_a_person_without_naming_the_item_or_the_loan(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("my date of birth is 1990-01-01 and the last four digits are 4821")
        escalation = the_escalation(demo)
        reminder.wait_for_the_server_to_hang_up()

    spoken = " ".join(reminder.ai_lines()).lower()
    assert lines.COULD_NOT_VERIFY in reminder.ai_lines()
    assert "date of birth was" not in spoken and "digits were" not in spoken
    assert not any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())
    assert escalation.reason is EscalationReason.VERIFICATION_FAILED
    assert outcome_of(demo) == (AttemptOutcome.CONNECTED, OutcomeDetail.VERIFICATION_FAILED)


def test_a_wrong_digits_answer_is_not_retried_there_is_one_handover_and_no_passcode(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("my date of birth is 1988-04-12 and the last four digits are 0000")
        the_escalation(demo)
        reminder.wait_for_the_server_to_hang_up()

    assert len(escalations(demo)) == 1
    assert outbox_bodies(demo) == []
    assert reminder.ai_lines().count(lines.ASK_FOR_BOTH_ITEMS) == 1


# --- the passcode expires ---


def let_the_code_expire(demo, reminder) -> None:
    reminder.call.wait_for_audio()
    demo.clock.advance(minutes=5)
    reminder.call.wait_for_transcript(len(reminder.call.transcript) + 1)


def test_an_expired_passcode_offers_one_resend_and_a_second_expiry_goes_to_a_person(demo):
    with reminder_call(demo) as reminder:
        reminder.give_the_verification_items()
        let_the_code_expire(demo, reminder)
        offered = reminder.ai_lines()[-1]
        reminder.say("yes")
        assert len(outbox_bodies(demo)) == 2
        let_the_code_expire(demo, reminder)
        escalation = the_escalation(demo)
        reminder.wait_for_the_server_to_hang_up()

    assert "new" in offered.lower() or "again" in offered.lower()
    assert escalation.reason is EscalationReason.PASSCODE_EXPIRED
    assert escalation.is_urgent is False
    assert len(escalations(demo)) == 1
    assert not any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())


def test_an_expired_passcode_that_is_resent_and_typed_correctly_reaches_the_overdue_statement(
    demo,
):
    from tests.card_support import code_in

    with reminder_call(demo) as reminder:
        reminder.give_the_verification_items()
        let_the_code_expire(demo, reminder)
        reminder.say("yes")
        new_code = code_in(outbox_bodies(demo)[0])
        reminder.type_the_code_from_the_text(digits=new_code)

    assert any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())
    assert escalations(demo) == []


# --- escalations are not urgent ---


def a_consent_refusal(demo, reminder) -> None:
    reminder.call.say("no")
    reminder.call.wait_for_transcript(3)


def a_wrong_passcode(demo, reminder) -> None:
    reminder.give_the_verification_items()
    reminder.type_the_code_from_the_text(digits="000000")


def a_person_requested_at_the_start(demo, reminder) -> None:
    reminder.agree_to_recording()
    reminder.say("can I speak to a person please")


def a_person_requested_at_the_overdue_statement(demo, reminder) -> None:
    reminder.reach_the_overdue_statement()
    reminder.say("I want to speak to a person")


NON_URGENT_CASES = {
    "consent refused": (a_consent_refusal, EscalationReason.CONSENT_REFUSED),
    "wrong passcode": (a_wrong_passcode, EscalationReason.VERIFICATION_FAILED),
    "a person asked for early": (a_person_requested_at_the_start, EscalationReason.HUMAN_REQUESTED),
    "a person asked for at T2": (
        a_person_requested_at_the_overdue_statement,
        EscalationReason.HUMAN_REQUESTED,
    ),
}


@pytest.mark.parametrize("case", list(NON_URGENT_CASES))
def test_an_outbound_escalation_is_not_urgent_and_appears_in_the_inbox(demo, case):
    step, reason = NON_URGENT_CASES[case]

    with reminder_call(demo) as reminder:
        step(demo, reminder)
        the_escalation(demo)
        demo.sign_in()
        [card] = demo.client.get("/api/escalations").json()

    assert card["reason"] == reason.value
    assert card["isUrgent"] is False
    assert card["cardBlockIntent"] is None


# --- the packet the supervisor sees ---


def test_below_t2_the_packet_shows_the_campaign_amount_no_promise_and_the_warning(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("I want to speak to a person")
        packet = packet_of(demo)

    assert packet == {
        "campaignName": "Overdue Loan Recovery Wave",
        "overdueAmountLabel": "₹36,900",
        "promiseStatusLabel": "No promise recorded",
        "isVerifiedForLoan": False,
        "notVerifiedWarning": NOT_VERIFIED,
    }


def test_at_t2_the_packet_is_verified_and_the_warning_is_null(demo):
    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("I want to speak to a person")
        packet = packet_of(demo)

    assert packet["isVerifiedForLoan"] is True
    assert packet["notVerifiedWarning"] is None
    assert packet["overdueAmountLabel"] == "₹36,900"


def test_an_inbound_call_escalation_has_no_outbound_packet(demo):
    from tests.support import demo_call

    with demo_call(demo, "cust-aarav") as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("can I speak to a person")
        call.wait_for_transcript(5)
        the_escalation(demo)
        demo.sign_in()
        [card] = demo.client.get("/api/escalations").json()
        summary = demo.client.get(f"/api/escalations/{card['id']}").json()["handoverSummary"]

    assert "outbound" not in summary


# --- the borrower asks for a person at any point ---

PERSON_REQUESTS = {
    "before saying who they are": lambda reminder: reminder.agree_to_recording(),
    "while giving the details": lambda reminder: reminder.confirm_it_is_them(),
    "while waiting for the code": lambda reminder: reminder.give_the_verification_items(),
    "at the overdue statement": lambda reminder: reminder.reach_the_overdue_statement(),
}


@pytest.mark.parametrize("moment", list(PERSON_REQUESTS))
def test_asking_for_a_person_at_any_point_ends_the_attempt_as_handed_to_a_person(demo, moment):
    with reminder_call(demo) as reminder:
        PERSON_REQUESTS[moment](reminder)
        reminder.say("I would like to talk to a person please")
        escalation = the_escalation(demo)

    wait_for_run_to_end(demo, reminder.campaign_id)
    assert escalation.reason is EscalationReason.HUMAN_REQUESTED
    assert outcome_of(demo) == (AttemptOutcome.CONNECTED, OutcomeDetail.HANDED_TO_PERSON)
    assert campaign_status(demo, reminder.campaign_id) == CampaignStatus.READY.value


def test_a_caller_who_keeps_asking_why_is_not_told_and_ends_as_not_available(demo):
    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        reminder.say("why are you calling")
        reminder.say("what is this about")
        reminder.say("what do you want")
        reminder.wait_for_the_server_to_hang_up()

    deferral = "I can share that once I've confirmed I'm speaking with Aarav."
    assert reminder.ai_lines()[2:] == [deferral, deferral, outbound_lines.NOT_AVAILABLE_GOODBYE]
    assert outcome_of(demo) == (AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)
    assert outbox_bodies(demo) == []
    assert escalations(demo) == []
