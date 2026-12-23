"""A lost card blocked over the real demo call socket (fake voice, real gates and database)."""

import re

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.banking.models import Card, CardBlock, CardBlockReason, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.models import Call, Speaker, Tier, Turn
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.verification import passcode
from callpilot.verification.models import PasscodeRecord, PasscodeStatus
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import (
    FIRST_CODE,
    REFERENCE_SHAPE,
    agree_to_recording,
    call_state_steps,
    code_in,
    drain,
    outbox_texts,
    press_keypad,
    reach_confirmation,
    reach_passcode_step,
    say_and_wait,
    wait_for_call_state,
)
from tests.support import demo_call, let_pipeline_settle, wait_until

DIYA_DEBIT = "card-cust-diya-debit"
SPOKEN_REFERENCE = re.compile(r"Your reference is (\w \w \w \w), (\w \w \w \w)\.")


@pytest.fixture
def diya_app(make_demo_app, monkeypatch):
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(FIRST_CODE))
    return make_demo_app(llm_brain=demo_reply)


def diya_card(demo_app) -> Card:
    with Session(demo_app.engine) as db:
        return db.get(Card, DIYA_DEBIT)


def audit_details(demo_app, kind: str) -> list[dict]:
    with Session(demo_app.engine) as db:
        events = db.exec(select(AuditEvent).where(AuditEvent.kind == kind).order_by(AuditEvent.id))
        return [event.details for event in events]


def stored_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def escalations(demo_app) -> list[Escalation]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(Escalation)))


def block_the_card(call) -> None:
    reach_confirmation(call)
    say_and_wait(call, "yes")


# --- the whole call ---


def spoken_reference_in(call) -> str:
    first, second = SPOKEN_REFERENCE.search(call.spoken_texts("ai")[-1]).groups()
    return "REF-" + (first + second).replace(" ", "")


def test_a_lost_card_is_blocked_in_the_database_after_both_checks_and_a_yes(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
        spoken_reference = spoken_reference_in(call)

    card = diya_card(diya_app)
    assert card.status is CardStatus.BLOCKED
    assert card.block_reference == spoken_reference
    assert REFERENCE_SHAPE.fullmatch(card.block_reference)
    assert card.blocked_at is not None


def test_the_block_row_records_the_call_customer_and_reason(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

    with Session(diya_app.engine) as db:
        block = db.exec(select(CardBlock)).one()
    assert (block.customer_id, block.call_id, block.reason) == (
        "cust-diya",
        stored_call(diya_app).id,
        CardBlockReason.LOST,
    )


def test_a_stolen_card_is_blocked_with_the_reason_stolen(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "my card was stolen")
        say_and_wait(call, "my date of birth is 1991-09-23 and the last four digits are 7364")
        press_keypad(call, FIRST_CODE)
        say_and_wait(call, "yes")

    with Session(diya_app.engine) as db:
        assert db.exec(select(CardBlock)).one().reason is CardBlockReason.STOLEN


def test_the_agent_says_it_will_verify_the_caller_before_blocking(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")

        assert call.spoken_texts("ai")[-1] == lines.VERIFY_BEFORE_BLOCKING


def test_before_verification_the_reply_does_not_mention_any_card_detail(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")

        said = call.spoken_texts("ai")[-1]
    assert "6183" not in said and "debit" not in said.lower()


def test_the_agent_says_it_is_sending_a_six_digit_code_by_text_message(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)

        assert call.spoken_texts("ai")[-1] == lines.SENDING_PASSCODE
    assert "6-digit code by text message" in lines.SENDING_PASSCODE


def test_the_passcode_text_is_in_the_outbox_for_the_caller_with_a_masked_phone(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)

        [text] = outbox_texts(diya_app, "cust-diya")
        assert code_in(text["body"]) == FIRST_CODE
        assert text["toMaskedPhone"] == "+91 ••••• 55678"
        assert text["sentAt"].startswith("2026-03-02T10:00")


def test_the_passcode_text_is_not_in_anyone_elses_outbox(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)

        assert outbox_texts(diya_app, "cust-aarav") == []


def test_the_agent_names_the_card_by_type_and_last_four_and_asks_to_confirm(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)

        assert call.spoken_texts("ai")[-1] == lines.confirm_card_to_block("debit card ending 6183")


def test_the_card_stays_active_until_the_caller_says_yes(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)

        assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_the_reference_is_spoken_in_two_groups_of_four_and_matches_the_stored_one(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

        spoken = SPOKEN_REFERENCE.search(call.spoken_texts("ai")[-1])
    first, second = spoken.groups()
    assert "REF-" + (first + second).replace(" ", "") == diya_card(diya_app).block_reference


def test_the_caller_can_hear_the_reference_once_more_but_not_twice(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
        reference = diya_card(diya_app).block_reference[4:]
        say_and_wait(call, "can you repeat that")

        again = call.spoken_texts("ai")[-1]
        assert again.startswith("Of course. Your reference is")
        assert again.count(" ") > 0 and again.replace(" ", "").replace(",", "").endswith(
            reference + "."
        )
        say_and_wait(call, "say that again")
        assert "Your reference is" not in call.spoken_texts("ai")[-1]


def test_the_transcript_carries_a_card_blocked_action_with_the_reference_and_masked_card(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

        action = call.transcript[-1]["action"]
    assert action == {
        "kind": "card_blocked",
        "reference": diya_card(diya_app).block_reference,
        "cards": [{"type": "debit", "lastFour": "6183"}],
    }


def test_the_action_turn_is_in_the_call_detail_for_a_signed_in_user(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
    diya_app.sign_in()

    detail = diya_app.client.get(f"/api/calls/{stored_call(diya_app).id}").json()

    [action_turn] = [turn for turn in detail["turns"] if turn["action"] is not None]
    assert action_turn["action"]["reference"] == diya_card(diya_app).block_reference
    assert action_turn["speaker"] == "ai"


def test_the_call_detail_shows_the_caller_reached_tier_t2(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

    assert stored_call(diya_app).tier is Tier.T2


def test_the_browser_is_told_t0_then_t1_with_the_keypad_then_t2(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        wait_for_call_state(call, "T1", True)
        press_keypad(call, FIRST_CODE)
        say_and_wait(call, "yes")
        wait_for_call_state(call, "T2", False)

        steps = [step for step in call_state_steps(call) if step != ("T1", False)]
    assert steps == [("T0", False), ("T1", True), ("T2", False)]


def test_the_keypad_is_never_shown_once_the_caller_is_at_t2(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
        wait_for_call_state(call, "T2", False)

        assert ("T2", True) not in call_state_steps(call)


def test_the_audit_trail_has_sent_passed_and_the_card_block(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

    passcode_results = [d["result"] for d in audit_details(diya_app, "passcode.outcome")]
    [blocked] = audit_details(diya_app, "card.blocked")
    assert passcode_results == ["sent", "passed"]
    assert blocked == {
        "customer_id": "cust-diya",
        "card_type": "debit",
        "last_four": "6183",
        "reason": "lost",
        "reference": diya_card(diya_app).block_reference,
    }


def test_the_audit_trail_records_the_card_block_request_and_the_verification(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)

    assert audit_details(diya_app, "card_block.requested") == [{"reason": "lost"}]
    assert [d["result"] for d in audit_details(diya_app, "verification.result")] == ["passed"]


def test_the_block_stays_in_place_for_a_later_call(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
    wait_until(lambda: stored_call(diya_app).ended_at is not None, "the first call to end")

    with demo_call(diya_app, "cust-diya") as second:
        reach_confirmation(second)

        assert second.spoken_texts("ai")[-1] == lines.NO_ACTIVE_CARD
    assert diya_card(diya_app).status is CardStatus.BLOCKED


def test_after_a_block_the_caller_can_still_ask_for_their_balance(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        block_the_card(call)
        say_and_wait(call, "what is my balance")

        assert "₹48,200.00" in call.spoken_texts("ai")[-1]


# --- the caller declines or is unsure ---


def test_saying_no_at_the_confirmation_blocks_nothing(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)
        say_and_wait(call, "no")

        assert call.spoken_texts("ai")[-1] == lines.NOTHING_BLOCKED
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert audit_details(diya_app, "card.blocked") == []


def test_two_unclear_answers_at_the_confirmation_block_nothing(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)
        say_and_wait(call, "hmm what")
        say_and_wait(call, "what do you mean")

        assert call.spoken_texts("ai")[-1] == lines.NOTHING_BLOCKED
    assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_one_unclear_answer_asks_again_and_a_yes_then_blocks(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)
        say_and_wait(call, "hmm what")
        say_and_wait(call, "yes")

        assert "Your reference is" in call.spoken_texts("ai")[-1]
    assert diya_card(diya_app).status is CardStatus.BLOCKED


# --- failing closed ---


def test_a_wrong_code_blocks_nothing_and_the_caller_is_told_they_will_be_connected(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, "264073")

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert audit_details(diya_app, "card.blocked") == []


def test_a_wrong_code_hands_the_call_to_the_phase_one_handover(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, "264073")
        wait_until(lambda: escalations(diya_app), "the escalation")

    [escalation] = escalations(diya_app)
    assert escalation.reason is EscalationReason.VERIFICATION_FAILED


def test_a_wrong_code_is_audited_as_wrong_and_the_call_never_reaches_t2(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        wait_for_call_state(call, "T1", True)
        press_keypad(call, "264073")
        drain(call)

        assert "T2" not in [tier for tier, _ in call_state_steps(call)]
    assert [d["result"] for d in audit_details(diya_app, "passcode.outcome")] == ["sent", "wrong"]
    assert stored_call(diya_app).tier is Tier.T1


def test_the_right_code_sent_after_a_wrong_one_does_not_rescue_the_call(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        press_keypad(call, "264073")
        call.send({"type": "dtmf", "digits": FIRST_CODE})
        let_pipeline_settle()

    assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_a_wrong_date_of_birth_on_a_card_block_call_sends_no_text_and_blocks_nothing(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")
        say_and_wait(call, "my date of birth is 1990-01-01 and the last four digits are 7364")

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert outbox_texts(diya_app) == []
    assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_wrong_last_four_digits_on_a_card_block_call_send_no_text_and_block_nothing(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")
        say_and_wait(call, "my date of birth is 1991-09-23 and the last four digits are 0000")

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert outbox_texts(diya_app) == []
    assert diya_card(diya_app).status is CardStatus.ACTIVE


def test_a_code_said_aloud_is_masked_and_the_agent_says_to_use_the_keypad(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "my code is seven three nine one five eight")

        assert call.spoken_texts("ai")[-1] == lines.USE_THE_KEYPAD
        assert call.spoken_texts("customer")[-1] == "my code is ••••"


def test_a_code_said_aloud_is_never_stored_and_never_sent_to_the_model(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        asked_before = len(diya_app.services.llm.received_contexts)
        say_and_wait(call, "739158")
        let_pipeline_settle()

        assert len(diya_app.services.llm.received_contexts) == asked_before
    with Session(diya_app.engine) as db:
        stored = [turn.text for turn in db.exec(select(Turn).order_by(Turn.id))]
    assert not any(FIRST_CODE in text for text in stored)
    assert stored[-2:] == ["••••", lines.USE_THE_KEYPAD]


@pytest.mark.parametrize(
    ("said", "stored"),
    [
        ("my code is 4.8.2.1.9.3", "my code is ••••"),
        ("482.193", "••••"),
        ("it's 482", "it's ••••"),
    ],
)
def test_a_code_said_with_dots_or_in_part_is_stored_masked_and_never_sent_to_the_model(
    diya_app, said, stored
):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        asked_before = len(diya_app.services.llm.received_contexts)
        say_and_wait(call, said)
        let_pipeline_settle()

        assert call.spoken_texts("ai")[-1] == lines.USE_THE_KEYPAD
        assert len(diya_app.services.llm.received_contexts) == asked_before
    with Session(diya_app.engine) as db:
        texts = [turn.text for turn in db.exec(select(Turn).order_by(Turn.id))]
    assert texts[-2:] == [stored, lines.USE_THE_KEYPAD]


def test_a_code_said_aloud_does_not_use_up_the_code_so_the_keypad_still_works(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "739158")
        press_keypad(call, FIRST_CODE)

        assert "debit card ending 6183" in call.spoken_texts("ai")[-1]
    with Session(diya_app.engine) as db:
        statuses = [r.status for r in db.exec(select(PasscodeRecord))]
    assert statuses == [PasscodeStatus.PASSED]


def test_the_keypad_entry_shows_in_the_transcript_as_fixed_text_from_the_customer(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_confirmation(call)

        entry = [t for t in call.transcript if t["text"] == "Entered the code on the keypad"]
    assert [t["speaker"] for t in entry] == [Speaker.CUSTOMER.value]


# --- the silence watch and the expiry ---


def test_no_are_you_still_there_is_asked_while_waiting_for_the_passcode(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        call.wait_for_audio()
        let_pipeline_settle()
        diya_app.clock.advance(minutes=4, seconds=59)
        drain(call)

        assert lines.ARE_YOU_STILL_THERE not in call.spoken_texts("ai")


def test_a_code_that_is_never_entered_is_offered_a_new_one_at_five_minutes(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        call.wait_for_audio()
        let_pipeline_settle()
        diya_app.clock.advance(minutes=5)
        call.wait_for_transcript(len(call.transcript) + 1)

        assert call.spoken_texts("ai")[-1] == lines.OFFER_NEW_CODE
    assert escalations(diya_app) == []
    assert diya_card(diya_app).status is CardStatus.ACTIVE
    assert [d["result"] for d in audit_details(diya_app, "passcode.outcome")] == ["sent", "expired"]
    assert audit_details(diya_app, "passcode.outcome")[-1]["ends_verification"] == "false"


def test_the_expired_code_no_longer_works_on_the_keypad(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)
        call.wait_for_audio()
        let_pipeline_settle()
        diya_app.clock.advance(minutes=5)
        call.wait_for_transcript(len(call.transcript) + 1)
        call.send({"type": "dtmf", "digits": FIRST_CODE})
        let_pipeline_settle()

    assert diya_card(diya_app).status is CardStatus.ACTIVE
