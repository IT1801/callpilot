"""Block references: what they look like, and what happens when one is already taken."""

import re

import pytest
from sqlmodel import Session, select

from callpilot.banking.card_blocks import (
    REFERENCE_ALPHABET,
    CardBlockFailed,
    block_cards,
    generate_reference,
)
from callpilot.banking.models import CardBlock, CardBlockReason, CardStatus
from tests.card_support import card_rows, t2_caller
from tests.support import START_OF_DAY_UTC

LOOK_ALIKES = "01OIL"
REFERENCE_SHAPE = re.compile(r"REF-[A-Z0-9]{8}")


def test_a_reference_is_ref_dash_and_eight_characters():
    assert REFERENCE_SHAPE.fullmatch(generate_reference())


def test_references_never_contain_the_look_alike_characters():
    references = "".join(generate_reference() for _ in range(500))

    body_characters = references.replace("REF-", "")
    assert set(body_characters).isdisjoint(LOOK_ALIKES)


def test_references_use_only_uppercase_letters_and_digits_from_the_alphabet():
    references = "".join(generate_reference() for _ in range(500))

    assert set(references.replace("REF-", "")) <= set(REFERENCE_ALPHABET)


def test_the_alphabet_has_every_letter_and_digit_except_the_look_alikes():
    expected = (set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")) - set(LOOK_ALIKES)

    assert set(REFERENCE_ALPHABET) == expected


def test_the_character_picker_can_be_injected_to_make_a_reference_predictable():
    assert generate_reference(choose=lambda alphabet: alphabet[0]) == "REF-22222222"


def test_the_picker_is_asked_to_choose_from_the_full_alphabet():
    seen = []

    def choose(alphabet: str) -> str:
        seen.append(alphabet)
        return alphabet[-1]

    generate_reference(choose=choose)

    assert seen == [REFERENCE_ALPHABET] * 8


def block_aarav_debit_with(seeded_engine, reference: str) -> None:
    with Session(seeded_engine) as db:
        block_cards(
            db,
            t2_caller(seeded_engine, "cust-aarav"),
            ["card-cust-aarav-debit"],
            CardBlockReason.LOST,
            "earlier-call",
            START_OF_DAY_UTC,
            lambda: reference,
        )


def test_a_reference_that_is_already_taken_is_replaced_by_a_fresh_one(seeded_engine):
    block_aarav_debit_with(seeded_engine, "REF-AAAAAAAA")
    offered = iter(["REF-AAAAAAAA", "REF-BBBBBBBB"])

    with Session(seeded_engine) as db:
        result = block_cards(
            db,
            t2_caller(seeded_engine, "cust-aarav"),
            ["card-cust-aarav-credit"],
            CardBlockReason.STOLEN,
            "call-2",
            START_OF_DAY_UTC,
            lambda: next(offered),
        )

    assert result.reference == "REF-BBBBBBBB"
    assert card_rows(seeded_engine)["card-cust-aarav-credit"].block_reference == "REF-BBBBBBBB"


def test_a_taken_reference_leaves_no_half_written_block_behind(seeded_engine):
    block_aarav_debit_with(seeded_engine, "REF-AAAAAAAA")
    offered = iter(["REF-AAAAAAAA", "REF-BBBBBBBB"])

    with Session(seeded_engine) as db:
        block_cards(
            db,
            t2_caller(seeded_engine, "cust-aarav"),
            ["card-cust-aarav-credit"],
            CardBlockReason.STOLEN,
            "call-2",
            START_OF_DAY_UTC,
            lambda: next(offered),
        )

    with Session(seeded_engine) as db:
        references = set(db.exec(select(CardBlock.reference)))
    assert references == {"REF-AAAAAAAA", "REF-BBBBBBBB"}


def test_after_three_taken_references_nothing_is_blocked_and_the_block_fails(seeded_engine):
    block_aarav_debit_with(seeded_engine, "REF-AAAAAAAA")
    offered_count = 0

    def always_taken() -> str:
        nonlocal offered_count
        offered_count += 1
        return "REF-AAAAAAAA"

    with Session(seeded_engine) as db, pytest.raises(CardBlockFailed):
        block_cards(
            db,
            t2_caller(seeded_engine, "cust-aarav"),
            ["card-cust-aarav-credit"],
            CardBlockReason.STOLEN,
            "call-2",
            START_OF_DAY_UTC,
            always_taken,
        )

    assert offered_count == 3
    credit = card_rows(seeded_engine)["card-cust-aarav-credit"]
    assert (credit.status, credit.block_reference) == (CardStatus.ACTIVE, None)


def test_a_successful_block_records_the_block_row_with_call_customer_and_reason(seeded_engine):
    with Session(seeded_engine) as db:
        block_cards(
            db,
            t2_caller(seeded_engine, "cust-diya"),
            ["card-cust-diya-debit"],
            CardBlockReason.SUSPECTED_FRAUD,
            "call-9",
            START_OF_DAY_UTC,
            lambda: "REF-CCCCCCCC",
        )

    with Session(seeded_engine) as db:
        block = db.get(CardBlock, "REF-CCCCCCCC")
    assert (block.call_id, block.customer_id, block.reason) == (
        "call-9",
        "cust-diya",
        CardBlockReason.SUSPECTED_FRAUD,
    )
