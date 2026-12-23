"""Failed and expired checks on a card-block call, over the real demo call socket.

Fake voice, real gates, real database. A free supervisor is signed in unless the test is about
the callback path, so the escalation stays open and can be read.
"""

import pytest
from sqlmodel import Session, select, update

from callpilot.audit.trail import AuditEvent
from callpilot.banking.models import Card, CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.models import Turn
from callpilot.dashboard.events import EventHub
from callpilot.escalation.models import Escalation, EscalationStatus
from callpilot.verification import passcode
from callpilot.verification.models import PasscodeRecord, PasscodeStatus
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import (
    FIRST_CODE,
    SECOND_CODE,
    agree_to_recording,
    call_state_steps,
    drain,
    outbox_texts,
    press_keypad,
    reach_confirmation,
    reach_passcode_step,
    say_and_wait,
    wait_for_call_state,
)
from tests.support import demo_call, let_pipeline_settle, wait_until
from tests.takeover_support import wait_for_server_to_hang_up

DIYA_DEBIT = "card-cust-diya-debit"
WRONG_CODE = "000000"
WRONG_DATE_DETAILS = "my date of birth is 1990-01-01 and the last four digits are 7364"
WRONG_DIGITS_DETAILS = "my date of birth is 1991-09-23 and the last four digits are 0000"


@pytest.fixture
def published(monkeypatch) -> list[dict]:
    events: list[dict] = []
    original = EventHub.publish

    def recording_publish(hub: EventHub, event: dict) -> None:
        events.append(event)
        original(hub, event)

    monkeypatch.setattr(EventHub, "publish", recording_publish)
    return events


@pytest.fixture
def diya_app(make_demo_app, monkeypatch, published):
    """Each text carries a different code: the first, then the second."""
    codes = iter([FIRST_CODE, SECOND_CODE, "111111"])
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(next(codes)))
    return make_demo_app(llm_brain=demo_reply)


# --- reading what the call left behind ---


def the_escalation(demo_app) -> Escalation | None:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first()


def wait_for_escalation(demo_app) -> Escalation:
    wait_until(lambda: the_escalation(demo_app) is not None, "the escalation")
    return the_escalation(demo_app)


def diya_card(demo_app) -> Card:
    with Session(demo_app.engine) as db:
        return db.get(Card, DIYA_DEBIT)


def card_blocks(demo_app) -> list[CardBlock]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(CardBlock)))


def passcode_statuses(demo_app) -> list[PasscodeStatus]:
    with Session(demo_app.engine) as db:
        return [r.status for r in db.exec(select(PasscodeRecord).order_by(PasscodeRecord.id))]


def passcode_audit(demo_app) -> list[tuple[str, str, str]]:
    with Session(demo_app.engine) as db:
        events = db.exec(
            select(AuditEvent).where(AuditEvent.kind == "passcode.outcome").order_by(AuditEvent.id)
        )
        return [
            (e.details["result"], e.details["send_number"], e.details["ends_verification"])
            for e in events
        ]


def created_event(published: list[dict]) -> dict:
    [event] = [e for e in published if e["type"] == "escalation.created"]
    return event


def handover_detail(demo_app, escalation_id: str) -> dict:
    demo_app.sign_in()
    response = demo_app.client.get(f"/api/escalations/{escalation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def passcode_timeline(detail: dict) -> list[str]:
    return [
        entry["result"]
        for entry in detail["handoverSummary"]["verificationTimeline"]
        if entry["check"] == "One-time passcode"
    ]


def spoken_since(call, count: int) -> list[str]:
    return [line["text"] for line in call.transcript[count:] if line["speaker"] == "ai"]


def let_the_code_expire(call, demo_app) -> None:
    call.wait_for_audio()
    let_pipeline_settle()
    demo_app.clock.advance(minutes=5)


def reach_the_expiry_offer(call, demo_app) -> None:
    reach_passcode_step(call)
    let_the_code_expire(call, demo_app)
    call.wait_for_transcript(len(call.transcript) + 1)
    assert call.spoken_texts("ai")[-1] == lines.OFFER_NEW_CODE


# --- date of birth or digits do not match ---


@pytest.mark.parametrize("details", [WRONG_DATE_DETAILS, WRONG_DIGITS_DETAILS])
def test_a_mismatch_sends_no_code_blocks_nothing_and_hands_over_urgently(
    diya_app, published, details
):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")
        say_and_wait(call, details)
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert outbox_texts(diya_app) == []
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert (escalation.reason.value, escalation.is_urgent) == ("verification_failed", True)
    assert escalation.card_block_intent.value == "lost"
    assert created_event(published)["isUrgent"] is True


def test_the_line_after_a_wrong_date_and_after_wrong_digits_is_the_same(make_demo_app):
    said = []
    for details in (WRONG_DATE_DETAILS, WRONG_DIGITS_DETAILS):
        app = make_demo_app(llm_brain=demo_reply)
        with demo_call(app, "cust-diya") as call:
            agree_to_recording(call)
            say_and_wait(call, "I lost my card")
            say_and_wait(call, details)
            said.append(call.spoken_texts("ai")[-1])

    assert said[0] == said[1]


# --- a wrong passcode ---


def test_a_wrong_code_blocks_nothing_and_hands_over_urgently_with_no_reason_given(
    diya_app, published
):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert (escalation.reason.value, escalation.is_urgent) == ("verification_failed", True)
    assert created_event(published)["isUrgent"] is True


def test_the_supervisor_sees_the_intent_the_passcode_steps_and_that_the_card_is_not_blocked(
    diya_app,
):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        escalation = wait_for_escalation(diya_app)
        drain(call)

        detail = handover_detail(diya_app, escalation.id)

    assert detail["isUrgent"] is True
    assert detail["handoverSummary"]["cardBlock"] == {
        "intent": "lost",
        "statusLabel": "Card not blocked",
    }
    assert passcode_timeline(detail) == ["sent", "wrong"]


def test_after_a_wrong_code_the_right_code_on_the_keypad_changes_nothing(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        wait_for_escalation(diya_app)
        call.send({"type": "dtmf", "digits": FIRST_CODE})
        drain(call)

    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert passcode_statuses(diya_app) == [PasscodeStatus.WRONG]
    assert card_blocks(diya_app) == []


@pytest.mark.parametrize(
    "asked", ["what is my balance", "show my recent transactions", "when is my next emi"]
)
def test_after_a_failed_check_no_account_information_is_shared(diya_app, asked):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        wait_for_escalation(diya_app)
        spoken_before = len(call.spoken_texts("ai"))
        call.say(asked)
        drain(call)

        assert len(call.spoken_texts("ai")) == spoken_before
    assert diya_app.services.tts.spoken_texts[-1] == lines.COULD_NOT_VERIFY


def test_after_a_failed_check_asking_to_block_the_card_again_blocks_nothing(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        wait_for_escalation(diya_app)
        call.say("please block my card now")
        call.say("yes")
        drain(call)

    assert card_blocks(diya_app) == []
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert len(outbox_texts(diya_app)) == 1


# --- the code expires ---


def test_at_five_minutes_the_caller_is_offered_a_new_code_and_the_keypad_is_hidden(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        wait_for_call_state(call, "T1", False)

        assert call_state_steps(call)[-1] == ("T1", False)
    assert the_escalation(diya_app) is None
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert passcode_audit(diya_app) == [("sent", "1", "false"), ("expired", "1", "false")]


def test_yes_to_the_offer_sends_a_new_code_and_brings_the_keypad_back(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)

        say_and_wait(call, "yes")

        assert call.spoken_texts("ai")[-1] == lines.SENT_NEW_CODE
        wait_for_call_state(call, "T1", True)
    assert len(outbox_texts(diya_app)) == 2
    assert passcode_statuses(diya_app) == [PasscodeStatus.EXPIRED, PasscodeStatus.PENDING]


def test_the_new_code_after_an_expiry_leads_to_the_card_confirmation(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        say_and_wait(call, "yes")

        press_keypad(call, SECOND_CODE)

        assert "debit card ending 6183" in call.spoken_texts("ai")[-1]


def test_the_old_code_after_a_resend_is_wrong_and_hands_over_urgently(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        say_and_wait(call, "yes")

        press_keypad(call, FIRST_CODE)
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert escalation.is_urgent is True
    assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_no_to_the_offer_connects_a_person_for_an_expired_code_as_urgent(diya_app, published):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)

        say_and_wait(call, "no thanks")
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.CONNECTING_TO_PERSON
    assert (escalation.reason.value, escalation.is_urgent) == ("passcode_expired", True)
    assert created_event(published)["isUrgent"] is True
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert passcode_audit(diya_app) == [
        ("sent", "1", "false"),
        ("expired", "1", "false"),
        ("expired", "1", "true"),
    ]


def test_an_unclear_answer_to_the_offer_gives_the_model_a_turn_with_the_resend_tool(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        turns_before = len(diya_app.services.llm.received_contexts)

        say_and_wait(call, "hmm, why did it expire")

        assert len(diya_app.services.llm.received_contexts) > turns_before
        assert "resend_passcode" in diya_app.services.llm.offered_tool_names[turns_before]
    assert len(outbox_texts(diya_app)) == 1


@pytest.mark.parametrize(
    "said", ["No, it did not arrive", "no I did not get it, send another", "No, I never got it"]
)
def test_asking_for_a_new_code_with_a_no_sends_one_and_never_reaches_the_model(diya_app, said):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        turns_before = len(diya_app.services.llm.received_contexts)

        say_and_wait(call, said)

        assert call.spoken_texts("ai")[-1] == lines.SENT_NEW_CODE
        wait_for_call_state(call, "T1", True)
        assert len(diya_app.services.llm.received_contexts) == turns_before
    assert the_escalation(diya_app) is None
    assert len(outbox_texts(diya_app)) == 2


def test_digits_said_while_the_offer_is_open_are_masked_and_the_offer_is_asked_again(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        turns_before = len(diya_app.services.llm.received_contexts)

        say_and_wait(call, "my code is seven three nine one five eight")

        assert call.spoken_texts("ai")[-1] == lines.OFFER_NEW_CODE
        assert call.spoken_texts("customer")[-1] == "my code is ••••"
        assert len(diya_app.services.llm.received_contexts) == turns_before
    with Session(diya_app.engine) as db:
        stored = [turn.text for turn in db.exec(select(Turn).order_by(Turn.id))]
    assert not any("seven three" in text for text in stored)
    assert lines.USE_THE_KEYPAD not in stored


def test_a_clear_yes_or_no_to_the_offer_never_reaches_the_model(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        turns_before = len(diya_app.services.llm.received_contexts)

        say_and_wait(call, "yes please")

        assert len(diya_app.services.llm.received_contexts) == turns_before


# --- the code did not arrive ---


def test_saying_the_code_did_not_arrive_sends_a_new_code_over_the_call(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)

        say_and_wait(call, "the code didn't arrive")

        assert call.spoken_texts("ai")[-1] == lines.SENT_NEW_CODE
        press_keypad(call, SECOND_CODE)
        assert "debit card ending 6183" in call.spoken_texts("ai")[-1]
    assert len(outbox_texts(diya_app)) == 2


def test_saying_it_a_second_time_connects_a_person_as_urgent_and_sends_nothing(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "the code didn't arrive")

        say_and_wait(call, "I still didn't get it, send it again")
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.NO_MORE_CODES
    assert (escalation.reason.value, escalation.is_urgent) == ("unresolved", True)
    assert len(outbox_texts(diya_app)) == 2


def test_a_code_that_expires_after_the_resend_connects_a_person_as_urgent(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_the_expiry_offer(call, diya_app)
        say_and_wait(call, "yes")
        let_the_code_expire(call, diya_app)
        call.wait_for_transcript(len(call.transcript) + 1)
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.CODE_EXPIRED_CONNECTING
        detail = handover_detail(diya_app, escalation.id)
    assert (escalation.reason.value, escalation.is_urgent) == ("passcode_expired", True)
    assert len(outbox_texts(diya_app)) == 2
    assert passcode_timeline(detail) == ["sent", "expired", "sent", "expired"]
    assert passcode_audit(diya_app)[-1] == ("expired", "2", "true")


# --- a block that cannot be completed ---


def test_a_block_that_cannot_be_completed_reads_no_reference_and_hands_over_urgently(diya_app):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)
        with Session(diya_app.engine) as db:
            db.exec(update(Card).where(Card.id == DIYA_DEBIT).values(status=CardStatus.BLOCKED))
            db.commit()

        say_and_wait(call, "yes")
        escalation = wait_for_escalation(diya_app)

        assert call.spoken_texts("ai")[-1] == lines.CARD_BLOCK_FAILED
        assert [line for line in call.transcript if line.get("action")] == []
        assert not any("REF-" in text for text in call.spoken_texts("ai"))
    assert (escalation.reason.value, escalation.is_urgent) == ("card_block_failed", True)
    assert card_blocks(diya_app) == []
    assert diya_card(diya_app).block_reference is None


# --- urgency on an unfinished or finished card-block call ---


def test_asking_for_a_person_after_reporting_the_card_is_urgent(diya_app, published):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")

        say_and_wait(call, "a person please")
        escalation = wait_for_escalation(diya_app)

    assert (escalation.reason.value, escalation.is_urgent) == ("human_requested", True)
    assert created_event(published)["isUrgent"] is True


def test_asking_for_a_person_after_the_card_was_blocked_is_not_urgent(diya_app, published):
    with diya_app.free_supervisor(), demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)
        say_and_wait(call, "yes")
        assert diya_card(diya_app).status is CardStatus.BLOCKED

        say_and_wait(call, "can I talk to a person")
        escalation = wait_for_escalation(diya_app)

    assert escalation.is_urgent is False
    assert created_event(published)["isUrgent"] is False


# --- no supervisor is free ---


def test_with_no_supervisor_free_the_urgent_escalation_goes_to_callback_and_stays_urgent(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, WRONG_CODE)
        wait_until(
            lambda: (
                (e := the_escalation(diya_app)) is not None
                and e.status is EscalationStatus.CALLBACK_NEEDED
            ),
            "the callback",
        )
        wait_for_server_to_hang_up(call)

        assert lines.CALLBACK_PROMISE in diya_app.services.tts.spoken_texts
    diya_app.sign_in()
    [card] = diya_app.client.get("/api/escalations").json()
    assert (card["status"], card["isUrgent"], card["cardBlockIntent"]) == (
        "callback_needed",
        True,
        "lost",
    )
