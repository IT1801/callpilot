"""A block that fails partway, and a caller with more than one active card."""

from sqlmodel import Session, select, update

from callpilot.banking.models import Card, CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.session import RunCodeAction
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action
from tests.card_support import CardBench, audit_events, card_rows

DIYA_DEBIT = "card-cust-diya-debit"


def block_the_card_behind_the_calls_back(bench: CardBench) -> None:
    with Session(bench.engine) as db:
        db.exec(update(Card).where(Card.id == DIYA_DEBIT).values(status=CardStatus.BLOCKED))
        db.commit()


def test_a_block_that_cannot_complete_says_so_and_hands_the_call_to_a_person(seeded_engine):
    bench = CardBench(seeded_engine)
    bench.reach_confirmation()
    block_the_card_behind_the_calls_back(bench)

    assert bench.session.handle_utterance("yes") == RunCodeAction(Action.BLOCK_CARD)
    outcome = bench.run_code_action(Action.BLOCK_CARD)

    assert outcome.say == lines.CARD_BLOCK_FAILED
    assert outcome.action is None
    assert bench.session.state is CallState.AWAITING_HUMAN


def test_a_failed_block_is_audited_and_records_no_block_and_no_reference(seeded_engine):
    bench = CardBench(seeded_engine)
    bench.reach_confirmation()
    block_the_card_behind_the_calls_back(bench)

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    [failed] = audit_events(seeded_engine, "card_block.failed")
    assert failed.details == {"cause": "could_not_block"}
    assert audit_events(seeded_engine, "card.blocked") == []
    with Session(seeded_engine) as db:
        assert db.exec(select(CardBlock)).all() == []
    assert card_rows(seeded_engine)[DIYA_DEBIT].block_reference is None
    assert bench.session.card_block.reference is None
    assert "reference" not in outcome.say.lower()


def test_a_caller_with_two_active_cards_is_asked_which_to_block(seeded_engine):
    bench = CardBench(seeded_engine, "cust-aarav")
    bench.reach_passcode_step()

    reply = bench.enter(bench.last_code())

    assert reply.text == lines.which_card_to_block(
        "credit card ending 7716 and your debit card ending 3052"
    )
    assert bench.session.state is CallState.T2_VERIFIED
    assert {card.status for card in card_rows(seeded_engine).values() if "aarav" in card.id} == {
        CardStatus.ACTIVE
    }
    assert audit_events(seeded_engine, "card.blocked") == []
