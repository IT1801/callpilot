"""After every block a confirmation text goes to the customer: card, reference and IST time."""

import re

import pytest
from sqlmodel import Session, update

from callpilot.banking.models import Card, CardStatus
from callpilot.conversation import lines
from tests.card_choice_support import AARAV_CREDIT, ChoiceBench
from tests.card_support import REFERENCE_SHAPE

AARAV_PHONE = "+91 98765 43210"
DIYA_PHONE = "+91 91234 55678"
AARAV_ACCOUNT = "501200004821"
FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")


def only_text(bench: ChoiceBench) -> str:
    [(customer, _phone, body)] = bench.confirmation_texts
    assert customer == bench.customer_id
    return body


def reference_in(text: str) -> str:
    return re.search(r"Reference (REF-\w{8})\.", text).group(1)


@pytest.mark.parametrize("reason", ["lost", "stolen", "suspected_fraud"])
def test_a_block_for_any_reason_sends_one_text_with_the_card_reference_and_ist_time(
    seeded_engine, reason
):
    bench = ChoiceBench(seeded_engine, "cust-diya", reason=reason)
    bench.at_the_card_question()

    outcome = bench.say_yes_and_block()

    body = only_text(bench)
    assert body == (
        "Nova Bank: your debit card ending 6183 was blocked at 02 Mar 2026, 15:30 IST. "
        f"Reference {outcome.action['reference']}."
    )
    assert REFERENCE_SHAPE.fullmatch(reference_in(body))


def test_the_text_goes_to_the_customers_registered_phone(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya")
    bench.at_the_card_question()
    bench.say_yes_and_block()

    [(_, phone, _)] = bench.confirmation_texts
    assert phone == DIYA_PHONE


def test_blocking_several_cards_sends_one_text_that_names_each_in_the_plural(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()

    outcome = bench.block("all of them")

    body = only_text(bench)
    assert body == (
        "Nova Bank: your credit card ending 7716 and debit card ending 3052 were blocked at "
        f"02 Mar 2026, 15:30 IST. Reference {outcome.action['reference']}."
    )


def test_blocking_one_of_two_cards_names_only_that_card(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.block("the credit one")

    body = only_text(bench)
    assert "credit card ending 7716 was blocked" in body
    assert "3052" not in body


def test_blocking_the_second_card_later_sends_a_second_text_with_its_own_reference(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.block("the credit one")
    bench.block("debit")

    first, second = bench.confirmation_bodies
    assert reference_in(first) != reference_in(second)
    assert "3052" in second and "7716" not in second


def test_the_text_shows_ist_when_it_is_already_the_next_day_there(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya")
    bench.at_the_card_question()
    bench.clock.advance(hours=13, minutes=30)

    bench.say_yes_and_block()

    assert "at 03 Mar 2026, 05:00 IST." in only_text(bench)


@pytest.mark.parametrize("customer", ["cust-diya", "cust-aarav"])
def test_the_text_holds_only_last_four_digits_and_never_a_full_card_or_account_number(
    seeded_engine, customer
):
    bench = ChoiceBench(seeded_engine, customer)
    bench.at_the_card_question()
    if customer == "cust-aarav":
        bench.block("all of them")
    else:
        bench.say_yes_and_block()

    body = only_text(bench)
    reference = reference_in(body)
    text_without_time = re.sub(r"\d{2} \w{3} \d{4}, \d{2}:\d{2}", "", body)
    text_without_reference = re.sub(r"REF-\w+", "", text_without_time)
    assert REFERENCE_SHAPE.fullmatch(reference)
    assert f"Reference {reference}." in body
    assert not re.search(r"\d{5,}", text_without_reference)
    assert AARAV_ACCOUNT not in body
    assert set(FOUR_DIGITS.findall(text_without_reference)) <= {"6183", "3052", "7716"}


def test_the_text_never_carries_the_passcode(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya")
    bench.at_the_card_question()
    code = bench.last_code()
    bench.say_yes_and_block()

    assert code not in only_text(bench)


def test_no_text_is_sent_before_the_caller_says_yes(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("all of them")

    assert bench.confirmation_texts == []


def test_declining_the_block_sends_no_text(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("all of them")
    bench.session.handle_utterance("no")

    assert bench.confirmation_texts == []


def test_a_block_that_cannot_complete_sends_no_text_and_reads_no_reference(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("the credit one")
    with Session(seeded_engine) as db:
        db.exec(update(Card).where(Card.id == AARAV_CREDIT).values(status=CardStatus.BLOCKED))
        db.commit()

    outcome = bench.say_yes_and_block()

    assert outcome.say == lines.CARD_BLOCK_FAILED
    assert bench.confirmation_texts == []


def test_the_passcode_texts_and_the_confirmation_text_are_separate_messages(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya")
    bench.at_the_card_question()
    bench.say_yes_and_block()

    assert len(bench.texts) == 1
    assert len(bench.confirmation_texts) == 1
    assert bench.texts[0][2] != only_text(bench)
