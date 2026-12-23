"""The wording and the IST time of the text that confirms a card block."""

from datetime import UTC, datetime

from callpilot.messaging.card_block_text import card_block_text

REFERENCE = "REF-7K2M9QXA"


def test_one_card_reads_as_was_blocked_with_the_reference():
    text = card_block_text(
        ["debit card ending 3052"], datetime(2026, 3, 2, 10, 0, tzinfo=UTC), REFERENCE
    )

    assert text == (
        "Nova Bank: your debit card ending 3052 was blocked at 02 Mar 2026, 15:30 IST. "
        "Reference REF-7K2M9QXA."
    )


def test_several_cards_are_joined_and_read_as_were_blocked():
    text = card_block_text(
        ["credit card ending 7716", "debit card ending 3052"],
        datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
        REFERENCE,
    )

    assert text.startswith(
        "Nova Bank: your credit card ending 7716 and debit card ending 3052 were blocked at"
    )


def test_the_time_is_shown_in_ist_even_when_that_is_the_next_day():
    text = card_block_text(
        ["debit card ending 3052"], datetime(2026, 3, 2, 23, 30, tzinfo=UTC), REFERENCE
    )

    assert "at 03 Mar 2026, 05:00 IST." in text


def test_a_time_without_a_zone_is_taken_as_utc():
    text = card_block_text(["debit card ending 3052"], datetime(2026, 3, 2, 10, 0), REFERENCE)

    assert "15:30 IST" in text
