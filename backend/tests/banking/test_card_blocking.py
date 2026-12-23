"""Blocking a card: only for a caller who passed the passcode, all-or-nothing, only their own cards."""

from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.banking.card_blocks import CardBlockFailed, block_cards
from callpilot.banking.cards import list_cards
from callpilot.banking.models import CardBlock, CardBlockReason, CardStatus, CardType
from callpilot.clock import as_utc
from tests.card_support import card_rows, t1_caller, t2_caller
from tests.support import START_OF_DAY_UTC

DIYA_DEBIT = "card-cust-diya-debit"
AARAV_DEBIT = "card-cust-aarav-debit"
AARAV_CREDIT = "card-cust-aarav-credit"


def block(engine, caller, card_ids, call_id="call-1", reason=CardBlockReason.LOST):
    with Session(engine) as db:
        return block_cards(
            db, caller, card_ids, reason, call_id, START_OF_DAY_UTC, lambda: "REF-XXXXXXXX"
        )


def stored_blocks(engine) -> list[CardBlock]:
    with Session(engine) as db:
        return list(db.exec(select(CardBlock)))


def statuses(engine) -> dict[str, CardStatus]:
    return {card_id: card.status for card_id, card in card_rows(engine).items()}


# --- only a caller who passed the passcode ---


def test_a_basic_verified_caller_cannot_block_a_card(seeded_engine):
    with pytest.raises(PermissionError):
        block(seeded_engine, t1_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT])


def test_a_refused_block_changes_nothing(seeded_engine):
    before = statuses(seeded_engine)

    with pytest.raises(PermissionError):
        block(seeded_engine, t1_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT])

    assert statuses(seeded_engine) == before
    assert stored_blocks(seeded_engine) == []


def test_an_unverified_caller_cannot_block_a_card(seeded_engine):
    with pytest.raises(PermissionError):
        block(seeded_engine, None, [DIYA_DEBIT])


def test_a_basic_verified_caller_cannot_list_cards(seeded_engine):
    with Session(seeded_engine) as db, pytest.raises(PermissionError):
        list_cards(db, t1_caller(seeded_engine, "cust-diya"))


def test_an_unverified_caller_cannot_list_cards(seeded_engine):
    with Session(seeded_engine) as db, pytest.raises(PermissionError):
        list_cards(db, None)


def test_a_caller_who_passed_the_passcode_sees_only_their_own_cards(seeded_engine):
    with Session(seeded_engine) as db:
        cards = list_cards(db, t2_caller(seeded_engine, "cust-aarav"))

    assert [(card.type, card.last_four) for card in cards] == [
        (CardType.CREDIT, "7716"),
        (CardType.DEBIT, "3052"),
    ]


def test_listed_cards_include_blocked_ones_with_their_status(seeded_engine):
    with Session(seeded_engine) as db:
        cards = list_cards(db, t2_caller(seeded_engine, "cust-ishita"))

    assert {(card.last_four, card.status) for card in cards} == {
        ("8847", CardStatus.ACTIVE),
        ("2290", CardStatus.BLOCKED),
    }


# --- the block itself ---


def test_blocking_a_card_marks_it_blocked_with_the_time_and_reference(seeded_engine):
    block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT])

    card = card_rows(seeded_engine)[DIYA_DEBIT]
    assert card.status is CardStatus.BLOCKED
    assert as_utc(card.blocked_at) == START_OF_DAY_UTC
    assert card.block_reference == "REF-XXXXXXXX"


def test_the_result_names_the_card_type_and_last_four_but_no_full_number(seeded_engine):
    result = block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT])

    assert result.reference == "REF-XXXXXXXX"
    assert [(card.card_type, card.last_four) for card in result.cards] == [(CardType.DEBIT, "6183")]


def test_blocking_one_card_leaves_the_customers_other_card_active(seeded_engine):
    block(seeded_engine, t2_caller(seeded_engine, "cust-aarav"), [AARAV_DEBIT])

    assert statuses(seeded_engine)[AARAV_CREDIT] is CardStatus.ACTIVE


def test_a_block_stays_in_place_for_a_later_session(seeded_engine):
    block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT])

    with Session(seeded_engine) as db:
        later = list_cards(db, t2_caller(seeded_engine, "cust-diya"))

    assert [card.status for card in later] == [CardStatus.BLOCKED]


# --- all or nothing ---


def test_when_one_card_was_no_longer_active_nothing_is_blocked(seeded_engine):
    block(seeded_engine, t2_caller(seeded_engine, "cust-aarav"), [AARAV_CREDIT], call_id="first")
    blocks_before = stored_blocks(seeded_engine)

    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-aarav"), [AARAV_DEBIT, AARAV_CREDIT])

    assert statuses(seeded_engine)[AARAV_DEBIT] is CardStatus.ACTIVE
    assert card_rows(seeded_engine)[AARAV_DEBIT].block_reference is None
    assert stored_blocks(seeded_engine) == blocks_before


def test_a_card_that_is_already_blocked_cannot_be_blocked_again(seeded_engine):
    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-rohan"), ["card-cust-rohan-debit"])

    assert stored_blocks(seeded_engine) == []


def test_an_already_blocked_card_keeps_its_earlier_block_time(seeded_engine):
    earlier = card_rows(seeded_engine)["card-cust-rohan-debit"].blocked_at

    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-rohan"), ["card-cust-rohan-debit"])

    assert card_rows(seeded_engine)["card-cust-rohan-debit"].blocked_at == earlier


def test_a_card_id_that_does_not_exist_blocks_nothing(seeded_engine):
    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT, "card-nobody"])

    assert statuses(seeded_engine)[DIYA_DEBIT] is CardStatus.ACTIVE
    assert stored_blocks(seeded_engine) == []


# --- only the caller's own cards ---


def test_a_card_on_another_account_is_not_blocked(seeded_engine):
    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [AARAV_DEBIT])

    assert statuses(seeded_engine)[AARAV_DEBIT] is CardStatus.ACTIVE
    assert stored_blocks(seeded_engine) == []


def test_asking_for_own_and_foreign_cards_together_blocks_neither(seeded_engine):
    with pytest.raises(CardBlockFailed):
        block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [DIYA_DEBIT, AARAV_DEBIT])

    assert statuses(seeded_engine)[DIYA_DEBIT] is CardStatus.ACTIVE
    assert statuses(seeded_engine)[AARAV_DEBIT] is CardStatus.ACTIVE


def test_blocking_all_of_a_customers_cards_uses_one_reference(seeded_engine):
    result = block(
        seeded_engine, t2_caller(seeded_engine, "cust-aarav"), [AARAV_DEBIT, AARAV_CREDIT]
    )

    references = {
        card.block_reference
        for card in card_rows(seeded_engine).values()
        if card.id in (AARAV_DEBIT, AARAV_CREDIT)
    }
    assert references == {result.reference}
    assert len(stored_blocks(seeded_engine)) == 1


def test_the_block_time_comes_from_the_injected_clock(seeded_engine):
    later = START_OF_DAY_UTC + timedelta(hours=3)
    with Session(seeded_engine) as db:
        block_cards(
            db,
            t2_caller(seeded_engine, "cust-diya"),
            [DIYA_DEBIT],
            CardBlockReason.LOST,
            "call-1",
            later,
            lambda: "REF-DDDDDDDD",
        )

    assert as_utc(card_rows(seeded_engine)[DIYA_DEBIT].blocked_at) == later


# --- a block needs at least one card ---


def test_blocking_no_cards_is_refused(seeded_engine):
    with pytest.raises(ValueError):
        block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [])


def test_blocking_no_cards_writes_no_block_and_changes_no_card(seeded_engine):
    before = statuses(seeded_engine)

    with pytest.raises(ValueError):
        block(seeded_engine, t2_caller(seeded_engine, "cust-diya"), [])

    assert stored_blocks(seeded_engine) == []
    assert statuses(seeded_engine) == before
