"""The made-up cards each Nova Bank customer has."""

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import Account, CardStatus, CardType
from tests.card_support import card_rows

EXPECTED = {
    "cust-diya": {(CardType.DEBIT, "6183", CardStatus.ACTIVE)},
    "cust-karan": {(CardType.DEBIT, "9031", CardStatus.ACTIVE)},
    "cust-aarav": {
        (CardType.DEBIT, "3052", CardStatus.ACTIVE),
        (CardType.CREDIT, "7716", CardStatus.ACTIVE),
    },
    "cust-ishita": {
        (CardType.DEBIT, "8847", CardStatus.ACTIVE),
        (CardType.CREDIT, "2290", CardStatus.BLOCKED),
    },
    "cust-rohan": {(CardType.DEBIT, "4469", CardStatus.BLOCKED)},
}


def cards_by_customer(engine) -> dict[str, set]:
    with Session(engine) as db:
        owner_by_account = {a.id: a.customer_id for a in db.exec(select(Account))}
    found: dict[str, set] = {}
    for card in card_rows(engine).values():
        found.setdefault(owner_by_account[card.account_id], set()).add(
            (card.type, card.last_four, card.status)
        )
    return found


def test_each_customer_has_the_seeded_cards(seeded_engine):
    assert cards_by_customer(seeded_engine) == EXPECTED


@pytest.mark.parametrize("customer_id", sorted(EXPECTED))
def test_no_card_ends_in_the_same_four_digits_as_its_owners_account(seeded_engine, customer_id):
    with Session(seeded_engine) as db:
        account = db.exec(select(Account).where(Account.customer_id == customer_id)).one()
    card_last_fours = {
        last_four for _, last_four, _ in cards_by_customer(seeded_engine)[customer_id]
    }

    assert account.account_number[-4:] not in card_last_fours


def test_a_card_that_starts_blocked_has_an_earlier_block_time_and_no_reference(seeded_engine):
    card = card_rows(seeded_engine)["card-cust-rohan-debit"]

    assert (card.status, card.blocked_at is not None, card.block_reference) == (
        CardStatus.BLOCKED,
        True,
        None,
    )


def test_no_card_row_holds_a_full_card_number(seeded_engine):
    for card in card_rows(seeded_engine).values():
        assert len(card.last_four) == 4
