"""The Card security page's "Card blocks" tab: one row per blocked card, newest first."""

import pytest
from sqlmodel import Session

from callpilot.banking.models import CardBlockReason, CardType
from callpilot.dashboard.card_security_queries import list_card_blocks
from tests.card_security_support import add_block, add_call, minutes_after_start

AARAV_DEBIT = "card-cust-aarav-debit"
AARAV_CREDIT = "card-cust-aarav-credit"
DIYA_DEBIT = "card-cust-diya-debit"
ISHITA_DEBIT = "card-cust-ishita-debit"


def blocks(engine):
    with Session(engine) as db:
        return list_card_blocks(db)


def test_a_fresh_database_has_no_card_blocks(seeded_engine):
    assert blocks(seeded_engine) == []


def test_a_block_of_one_card_is_one_row_with_the_call_customer_card_reason_and_reference(
    seeded_engine,
):
    add_call(seeded_engine, "call-1", "cust-diya")
    add_block(seeded_engine, "REF-AAAAAAAA", "call-1", "cust-diya", [DIYA_DEBIT])

    [row] = blocks(seeded_engine)

    assert (row.call_id, row.customer_name, row.card_type, row.last_four) == (
        "call-1",
        "Diya Kapoor",
        CardType.DEBIT,
        "6183",
    )
    assert (row.reason, row.reference) == (CardBlockReason.LOST, "REF-AAAAAAAA")


def test_blocking_all_cards_gives_one_row_per_card_sharing_the_reference(seeded_engine):
    add_call(seeded_engine, "call-1", "cust-aarav")
    add_block(seeded_engine, "REF-AAAAAAAA", "call-1", "cust-aarav", [AARAV_DEBIT, AARAV_CREDIT])

    rows = blocks(seeded_engine)

    assert sorted((r.card_type, r.last_four, r.reference) for r in rows) == [
        (CardType.CREDIT, "7716", "REF-AAAAAAAA"),
        (CardType.DEBIT, "3052", "REF-AAAAAAAA"),
    ]


def test_cards_blocked_before_any_call_have_no_reference_and_are_not_listed(seeded_engine):
    # The seed data has a blocked card for Rohan and one for Ishita, with no CardBlock.
    assert blocks(seeded_engine) == []


@pytest.mark.parametrize("reason", list(CardBlockReason))
def test_each_block_reason_is_carried_on_the_row(seeded_engine, reason):
    add_call(seeded_engine, "call-1", "cust-diya")
    add_block(seeded_engine, "REF-AAAAAAAA", "call-1", "cust-diya", [DIYA_DEBIT], reason=reason)

    assert [r.reason for r in blocks(seeded_engine)] == [reason]


def test_the_time_is_in_indian_standard_time(seeded_engine):
    add_call(seeded_engine, "call-1", "cust-diya")
    add_block(
        seeded_engine, "REF-AAAAAAAA", "call-1", "cust-diya", [DIYA_DEBIT],
        blocked_at=minutes_after_start(0),
    )  # fmt: skip

    [row] = blocks(seeded_engine)

    assert row.blocked_at_ist == "2026-03-02T15:30:00+05:30"


def test_the_newest_block_comes_first(seeded_engine):
    add_call(seeded_engine, "call-old", "cust-diya")
    add_call(seeded_engine, "call-new", "cust-ishita")
    add_block(
        seeded_engine, "REF-OLDOLDOL", "call-old", "cust-diya", [DIYA_DEBIT],
        blocked_at=minutes_after_start(1),
    )  # fmt: skip
    add_block(
        seeded_engine, "REF-NEWNEWNE", "call-new", "cust-ishita", [ISHITA_DEBIT],
        blocked_at=minutes_after_start(30),
    )  # fmt: skip

    assert [r.reference for r in blocks(seeded_engine)] == ["REF-NEWNEWNE", "REF-OLDOLDOL"]


def test_blocks_made_at_the_same_moment_are_ordered_by_reference(seeded_engine):
    add_call(seeded_engine, "call-1", "cust-diya")
    add_call(seeded_engine, "call-2", "cust-ishita")
    add_block(seeded_engine, "REF-BBBBBBBB", "call-1", "cust-diya", [DIYA_DEBIT])
    add_block(seeded_engine, "REF-AAAAAAAA", "call-2", "cust-ishita", [ISHITA_DEBIT])

    assert [r.reference for r in blocks(seeded_engine)] == ["REF-AAAAAAAA", "REF-BBBBBBBB"]


def test_cards_in_the_same_block_are_ordered_by_card_id(seeded_engine):
    add_call(seeded_engine, "call-1", "cust-aarav")
    add_block(seeded_engine, "REF-AAAAAAAA", "call-1", "cust-aarav", [AARAV_DEBIT, AARAV_CREDIT])

    assert [r.last_four for r in blocks(seeded_engine)] == ["7716", "3052"]  # credit id < debit id


def test_the_block_order_does_not_depend_on_the_order_rows_were_inserted(seeded_engine):
    add_call(seeded_engine, "call-1", "cust-diya")
    add_call(seeded_engine, "call-2", "cust-ishita")
    add_block(
        seeded_engine, "REF-NEWNEWNE", "call-2", "cust-ishita", [ISHITA_DEBIT],
        blocked_at=minutes_after_start(30),
    )  # fmt: skip
    add_block(
        seeded_engine, "REF-OLDOLDOL", "call-1", "cust-diya", [DIYA_DEBIT],
        blocked_at=minutes_after_start(1),
    )  # fmt: skip

    assert [r.reference for r in blocks(seeded_engine)] == ["REF-NEWNEWNE", "REF-OLDOLDOL"]
