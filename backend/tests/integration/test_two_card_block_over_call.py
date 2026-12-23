"""Callers with two cards, and suspected fraud, over the real demo call socket.

Fake voice, real gates and database. The offline stand-in model reads the caller's card choice.
"""

import json

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.banking.models import Card, CardBlock, CardBlockReason, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.models import Call
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.verification import passcode
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import (
    FIRST_CODE,
    agree_to_recording,
    outbox_texts,
    press_keypad,
    say_and_wait,
)
from tests.support import demo_call, wait_until

AARAV_DETAILS_SAID = "my date of birth is 1988-04-12 and the last four digits are 4821"
DIYA_DETAILS_SAID = "my date of birth is 1991-09-23 and the last four digits are 7364"
CREDIT_7716 = "credit card ending 7716"
DEBIT_3052 = "debit card ending 3052"
CARD_FACTS = ["3052", "7716", "debit card", "credit card"]


@pytest.fixture
def what_the_model_was_given() -> list[str]:
    """The whole conversation (system prompt and tool results included) at each model run."""
    return []


@pytest.fixture
def app(make_demo_app, monkeypatch, what_the_model_was_given):
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(FIRST_CODE))

    def recording_brain(messages, tool_names):
        what_the_model_was_given.append(json.dumps(messages, default=str).lower())
        return demo_reply(messages, tool_names)

    return make_demo_app(llm_brain=recording_brain)


def reach_the_card_question(call, said: str = "I lost my card", details: str = AARAV_DETAILS_SAID):
    agree_to_recording(call)
    say_and_wait(call, said)
    say_and_wait(call, details)
    press_keypad(call, FIRST_CODE)


def cards(app) -> dict[str, Card]:
    with Session(app.engine) as db:
        return {card.id: card for card in db.exec(select(Card))}


def blocks(app) -> list[CardBlock]:
    with Session(app.engine) as db:
        return list(db.exec(select(CardBlock)))


def audit_details(app, kind: str) -> list[dict]:
    with Session(app.engine) as db:
        events = db.exec(select(AuditEvent).where(AuditEvent.kind == kind).order_by(AuditEvent.id))
        return [event.details for event in events]


def the_call(app) -> Call:
    with Session(app.engine) as db:
        return db.exec(select(Call)).one()


# --- two cards ---


def test_the_agent_lists_both_cards_after_the_passcode_and_blocks_nothing(app):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)

        assert call.spoken_texts("ai")[-1] == lines.which_card_to_block(
            f"{CREDIT_7716} and your {DEBIT_3052}"
        )
    assert {c.status for k, c in cards(app).items() if "aarav" in k} == {CardStatus.ACTIVE}


def test_the_model_sees_no_card_data_until_the_passcode_has_passed(app, what_the_model_was_given):
    with demo_call(app, "cust-aarav") as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")
        say_and_wait(call, AARAV_DETAILS_SAID)
        runs_before_the_passcode = list(what_the_model_was_given)

    assert len(runs_before_the_passcode) == 2
    for given in runs_before_the_passcode:
        for fact in CARD_FACTS:
            assert fact not in given


def test_the_caller_picks_the_credit_card_and_only_it_is_blocked(app):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, "the credit one")
        assert call.spoken_texts("ai")[-1] == lines.confirm_chosen_cards(CREDIT_7716, False)
        say_and_wait(call, "yes")

    rows = cards(app)
    assert rows["card-cust-aarav-credit"].status is CardStatus.BLOCKED
    assert rows["card-cust-aarav-debit"].status is CardStatus.ACTIVE


def test_a_card_that_cannot_be_matched_is_said_so_over_the_call_and_the_list_is_repeated(app):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, "the one ending 1234")

        assert call.spoken_texts("ai")[-1] == lines.could_not_match_card(
            f"{CREDIT_7716} and your {DEBIT_3052}"
        )
    assert blocks(app) == []


def test_saying_no_at_the_confirmation_blocks_nothing_and_asks_what_else(app):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, "debit")
        say_and_wait(call, "no")

        assert call.spoken_texts("ai")[-1] == lines.NOTHING_BLOCKED
    assert blocks(app) == []


def block_all(call) -> None:
    reach_the_card_question(call)
    say_and_wait(call, "all of them")
    say_and_wait(call, "yes")


def test_blocking_all_cards_blocks_both_under_one_reference(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

    [block] = blocks(app)
    rows = cards(app)
    assert rows["card-cust-aarav-credit"].block_reference == block.reference
    assert rows["card-cust-aarav-debit"].block_reference == block.reference
    assert [e["reference"] for e in audit_details(app, "card.blocked")] == [block.reference] * 2


def test_blocking_all_cards_writes_one_audit_event_per_card(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

    events = audit_details(app, "card.blocked")
    assert sorted((e["card_type"], e["last_four"]) for e in events) == [
        ("credit", "7716"),
        ("debit", "3052"),
    ]


def test_blocking_all_cards_reads_out_one_reference(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

        said = call.spoken_texts("ai")[-1]
    assert said.count("Your reference is") == 1
    assert f"Your {CREDIT_7716} and your {DEBIT_3052} are now blocked" in said


def test_the_socket_carries_one_card_blocked_action_listing_both_cards(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

        action = call.transcript[-1]["action"]
    assert action == {
        "kind": "card_blocked",
        "reference": blocks(app)[0].reference,
        "cards": [
            {"type": "credit", "lastFour": "7716"},
            {"type": "debit", "lastFour": "3052"},
        ],
    }


def test_the_call_detail_has_the_same_multi_card_action(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)
    app.sign_in()

    detail = app.client.get(f"/api/calls/{the_call(app).id}").json()

    [action_turn] = [turn for turn in detail["turns"] if turn["action"] is not None]
    assert action_turn["action"]["reference"] == blocks(app)[0].reference
    assert action_turn["action"]["cards"] == [
        {"type": "credit", "lastFour": "7716"},
        {"type": "debit", "lastFour": "3052"},
    ]


def test_the_confirmation_text_is_in_the_dev_outbox_after_the_passcode_text(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

    confirmation, passcode_text = outbox_texts(app, "cust-aarav")
    assert confirmation["body"].startswith(
        "Nova Bank: your credit card ending 7716 and debit card ending 3052 were blocked at "
    )
    assert confirmation["body"].endswith(f"IST. Reference {blocks(app)[0].reference}.")
    assert FIRST_CODE in passcode_text["body"] and FIRST_CODE not in confirmation["body"]
    assert confirmation["toMaskedPhone"] == passcode_text["toMaskedPhone"]


def test_the_confirmation_text_is_in_ist_and_has_no_full_number(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

    [confirmation, _] = outbox_texts(app, "cust-aarav")
    assert "15:30 IST" in confirmation["body"]
    assert "501200004821" not in confirmation["body"]


def test_the_confirmation_text_is_not_in_another_customers_outbox(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)

    assert outbox_texts(app, "cust-diya") == []


def test_after_blocking_all_the_caller_can_still_ask_for_their_balance(app):
    with demo_call(app, "cust-aarav") as call:
        block_all(call)
        say_and_wait(call, "what is my balance")

        assert "₹1,24,350.50" in call.spoken_texts("ai")[-1]


# --- suspected fraud ---


def block_for_fraud(call) -> None:
    reach_the_card_question(call, "I think someone is using my card", details=DIYA_DETAILS_SAID)
    say_and_wait(call, "yes")


def test_a_fraud_report_is_recorded_as_suspected_fraud_on_the_block_the_audit_and_the_call(app):
    with demo_call(app, "cust-diya") as call:
        block_for_fraud(call)
        wait_until(lambda: the_call(app).card_block_intent, "the intent")

    assert blocks(app)[0].reason is CardBlockReason.SUSPECTED_FRAUD
    assert audit_details(app, "card.blocked")[0]["reason"] == "suspected_fraud"
    assert audit_details(app, "card_block.requested") == [{"reason": "suspected_fraud"}]
    assert the_call(app).card_block_intent is CardBlockReason.SUSPECTED_FRAUD


def test_after_the_fraud_block_the_agent_offers_a_person_for_the_transactions(app):
    with demo_call(app, "cust-diya") as call:
        block_for_fraud(call)

        assert call.spoken_texts("ai")[-1].endswith(lines.FRAUD_REVIEW_OFFER)


def test_accepting_the_offer_creates_an_urgent_fraud_review_escalation(app):
    with app.free_supervisor(), demo_call(app, "cust-diya") as call:
        block_for_fraud(call)
        say_and_wait(call, "yes please")
        wait_until(lambda: escalations(app), "the escalation")

    [escalation] = escalations(app)
    assert escalation.reason is EscalationReason.FRAUD_REVIEW
    assert escalation.is_urgent is True
    assert escalation.card_block_intent is CardBlockReason.SUSPECTED_FRAUD


def test_declining_the_offer_creates_no_escalation_and_the_call_goes_on(app):
    with app.free_supervisor(), demo_call(app, "cust-diya") as call:
        block_for_fraud(call)
        say_and_wait(call, "no thanks")

        assert call.spoken_texts("ai")[-1] == lines.FRAUD_REVIEW_DECLINED
        say_and_wait(call, "what is my balance")
        assert "₹48,200.00" in call.spoken_texts("ai")[-1]

    assert escalations(app) == []


def escalations(app) -> list[Escalation]:
    with Session(app.engine) as db:
        return list(db.exec(select(Escalation)))


def test_a_phrase_excluding_one_card_never_blocks_both_even_after_a_yes_naming_one(app):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, "not the credit one, the debit one")
        say_and_wait(call, "yes, just the debit")

    assert blocks(app) == []
    assert {c.status for k, c in cards(app).items() if "aarav" in k} == {CardStatus.ACTIVE}


@pytest.mark.parametrize(
    "said",
    [
        "debit and credit no",
        "the debit and the credit can stay",
        "block the debit and hold the credit",
        "both, sorry, the debit one",
        "debit and credit nahi",
        "block all of them but the one in my wallet",
    ],
)
def test_a_loose_phrase_over_the_call_lists_the_cards_again_and_blocks_nothing(app, said):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, said)

        assert call.spoken_texts("ai")[-1] == lines.could_not_match_card(
            f"{CREDIT_7716} and your {DEBIT_3052}"
        )
    assert blocks(app) == []


@pytest.mark.parametrize(
    "answer", ["yes, only that one", "yes, the visa", "yes, three zero five two"]
)
def test_a_yes_with_more_than_a_bare_yes_over_the_call_never_blocks_both(app, answer):
    with demo_call(app, "cust-aarav") as call:
        reach_the_card_question(call)
        say_and_wait(call, "debit and credit")
        say_and_wait(call, answer)
        say_and_wait(call, answer)

        assert call.spoken_texts("ai")[-1] == lines.NOTHING_BLOCKED
    assert blocks(app) == []
    assert {c.status for k, c in cards(app).items() if "aarav" in k} == {CardStatus.ACTIVE}
