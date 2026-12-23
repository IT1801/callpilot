"""A whole lost-card call against the real Sarvam model: `SARVAM_API_KEY=... uv run pytest -m llm`.

Covers "With CALLPILOT_PROVIDERS=real, the same lost-card call completes end to end" as far as
a test can without audio. The model is real (the same model, prompts and tools the live call
uses, asked over Sarvam's chat endpoint). The conversation gates, tool runner, passcode service,
outbox and database are the production ones.

The audio is faked: speech-to-text and text-to-speech are replaced by text in and captured text
out. Real audio would need a spoken-audio fixture and a live microphone path, would make the
run slow and flaky, and would test Sarvam's speech models rather than this app's call logic.
"""

import os

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import Card, CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from tests.card_support import DIYA_DETAILS_SAID, REFERENCE_SHAPE
from tests.llm.support import ask_the_model_for_a_call
from tests.text_call import TextCall

pytestmark = [
    pytest.mark.llm,
    pytest.mark.skipif(not os.environ.get("SARVAM_API_KEY"), reason="SARVAM_API_KEY is not set"),
]

DIYA_DEBIT = "card-cust-diya-debit"


def test_a_lost_card_call_with_the_real_model_ends_with_the_card_blocked_and_a_reference(
    seeded_engine,
):
    call = TextCall(seeded_engine, ask_the_model_for_a_call)

    call.caller_says("I lost my card")
    assert call.session.state is CallState.COLLECTING_VERIFICATION
    call.caller_says(DIYA_DETAILS_SAID)
    assert call.session.state is CallState.AWAITING_PASSCODE
    call.caller_types_code_from_the_text_message()
    assert call.session.state is CallState.CONFIRMING_CARD_BLOCK
    call.caller_says("yes")

    with Session(seeded_engine) as db:
        card = db.get(Card, DIYA_DEBIT)
        [block] = db.exec(select(CardBlock)).all()
    assert card.status is CardStatus.BLOCKED
    assert REFERENCE_SHAPE.fullmatch(card.block_reference)
    assert block.reference == card.block_reference
    assert call.spoken[0] == lines.VERIFY_BEFORE_BLOCKING
    assert "Your reference is" in call.spoken[-1]


def test_a_lost_card_call_where_the_first_code_did_not_arrive_still_ends_in_a_block(seeded_engine):
    call = TextCall(seeded_engine, ask_the_model_for_a_call)

    call.caller_says("I lost my card")
    call.caller_says(DIYA_DETAILS_SAID)
    call.caller_says("the code didn't arrive, please send it again")
    assert call.session.state is CallState.AWAITING_PASSCODE
    assert call.spoken[-1] == lines.SENT_NEW_CODE
    assert len(call.outbox.newest_first("cust-diya")) == 2
    call.caller_types_code_from_the_text_message()
    assert call.session.state is CallState.CONFIRMING_CARD_BLOCK
    call.caller_says("yes")

    with Session(seeded_engine) as db:
        assert db.get(Card, DIYA_DEBIT).status is CardStatus.BLOCKED
    assert "Your reference is" in call.spoken[-1]
