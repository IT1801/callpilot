"""The whole lost-card call as text, through the production gates, with the offline fake model.

This is the same script and the same path as the opt-in real-model test in
tests/llm/test_lost_card_call_end_to_end.py; only the model differs.
"""

import re

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import Card, CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from tests.card_support import DIYA_DETAILS_SAID, REFERENCE_SHAPE, audit_events
from tests.text_call import TextCall, fake_model

DIYA_DEBIT = "card-cust-diya-debit"
SPOKEN_REFERENCE = re.compile(r"Your reference is (\w \w \w \w), (\w \w \w \w)\.")


@pytest.fixture
def call(seeded_engine) -> TextCall:
    return TextCall(seeded_engine, fake_model)


def diya_card(engine) -> Card:
    with Session(engine) as db:
        return db.get(Card, DIYA_DEBIT)


def reach_confirmation(call: TextCall) -> None:
    call.caller_says("I lost my card")
    call.caller_says(DIYA_DETAILS_SAID)
    call.caller_types_code_from_the_text_message()


def test_a_lost_card_call_runs_from_the_report_to_the_spoken_reference(call):
    reach_confirmation(call)
    call.caller_says("yes")

    assert call.spoken[:3] == [
        lines.VERIFY_BEFORE_BLOCKING,
        lines.SENDING_PASSCODE,
        lines.confirm_card_to_block("debit card ending 6183"),
    ]
    assert "Your reference is" in call.spoken[3]
    assert call.session.state is CallState.T2_VERIFIED


def test_the_card_is_blocked_in_the_database_and_the_spoken_reference_is_the_stored_one(
    call, seeded_engine
):
    reach_confirmation(call)
    call.caller_says("yes")

    card = diya_card(seeded_engine)
    first, second = SPOKEN_REFERENCE.search(call.spoken[-1]).groups()
    assert card.status is CardStatus.BLOCKED
    assert REFERENCE_SHAPE.fullmatch(card.block_reference)
    assert card.block_reference == "REF-" + (first + second).replace(" ", "")


def test_the_card_stays_active_until_the_caller_says_yes(call, seeded_engine):
    reach_confirmation(call)

    assert diya_card(seeded_engine).status is CardStatus.ACTIVE


def test_the_model_is_asked_for_the_block_only_once_and_never_again_while_verifying(call):
    reach_confirmation(call)

    assert call.tools_called == ["start_card_block", "collect_verification"]


def test_a_hesitant_answer_does_not_block(call, seeded_engine):
    reach_confirmation(call)
    call.caller_says("okay let me think")

    assert diya_card(seeded_engine).status is CardStatus.ACTIVE
    assert call.spoken[-1] == lines.confirm_card_to_block_again("debit card ending 6183")


def test_a_no_blocks_nothing_and_writes_no_block_row(call, seeded_engine):
    reach_confirmation(call)
    call.caller_says("no")

    with Session(seeded_engine) as db:
        assert db.exec(select(CardBlock)).all() == []
    assert call.spoken[-1] == lines.NOTHING_BLOCKED
    assert audit_events(seeded_engine, "card.blocked") == []
