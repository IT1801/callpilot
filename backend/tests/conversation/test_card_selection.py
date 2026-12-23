"""Matching what the caller said to the cards they hold."""

import pytest

from callpilot.banking.models import Card, CardStatus, CardType
from callpilot.conversation.card_selection import EVERY_CARD_REQUEST, select_cards

DEBIT = Card(id="debit", account_id="a", type=CardType.DEBIT, last_four="3052")
CREDIT = Card(id="credit", account_id="a", type=CardType.CREDIT, last_four="7716")
BLOCKED_CREDIT = Card(
    id="credit", account_id="a", type=CardType.CREDIT, last_four="2290", status=CardStatus.BLOCKED
)
SECOND_DEBIT = Card(id="debit-2", account_id="a", type=CardType.DEBIT, last_four="5544")

TWO_CARDS = [CREDIT, DEBIT]


def active_ids(said: str, cards=TWO_CARDS) -> list[str]:
    return [card.id for card in select_cards(said, cards).active]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("the credit one", ["credit"]),
        ("Credit", ["credit"]),
        ("my CREDIT card please", ["credit"]),
        ("debit", ["debit"]),
        ("the debit card", ["debit"]),
        ("the one ending 7716", ["credit"]),
        ("ending 3052", ["debit"]),
        ("3052", ["debit"]),
        ("7 7 1 6", ["credit"]),
        ("3-0-5-2", ["debit"]),
    ],
)
def test_one_card_is_picked_by_its_type_or_its_last_four_digits(said, expected):
    assert active_ids(said) == expected


@pytest.mark.parametrize(
    "said",
    ["all", "all of them", "both", "both of them", "every card", "everything", "ALL"],
)
def test_a_word_for_everything_picks_every_active_card(said):
    assert sorted(active_ids(said)) == ["credit", "debit"]


def test_naming_both_types_picks_both_cards():
    assert sorted(active_ids("the debit and the credit")) == ["credit", "debit"]


def test_naming_both_last_fours_picks_both_cards():
    assert sorted(active_ids("7716 and 3052")) == ["credit", "debit"]


def test_a_type_that_disagrees_with_the_last_four_digits_picks_nothing():
    assert active_ids("the credit one ending 3052") == []


@pytest.mark.parametrize("said", ["the other one", "my card", "", "the green one", "9999"])
def test_words_that_name_no_card_pick_nothing(said):
    chosen = select_cards(said, TWO_CARDS)

    assert chosen.active == () and chosen.blocked == ()


def test_last_four_digits_that_belong_to_no_card_pick_nothing_even_with_a_type_beside_them():
    chosen = select_cards("credit 1234", TWO_CARDS)

    assert chosen.active == ()


def test_a_number_longer_than_four_digits_is_not_taken_for_a_last_four():
    assert active_ids("12377165") == []


def test_a_type_that_two_active_cards_share_is_too_vague_to_pick_either():
    chosen = select_cards("debit", [DEBIT, SECOND_DEBIT, CREDIT])

    assert chosen.active == ()


def test_a_type_shared_by_two_cards_does_not_stop_the_other_type_being_picked():
    chosen = select_cards("debit and credit", [DEBIT, SECOND_DEBIT, CREDIT])

    assert [card.id for card in chosen.active] == ["credit"]


def test_last_four_digits_still_pick_one_of_two_cards_of_the_same_type():
    chosen = select_cards("ending 5544", [DEBIT, SECOND_DEBIT, CREDIT])

    assert [card.id for card in chosen.active] == ["debit-2"]


def test_everything_picks_both_cards_of_the_same_type():
    chosen = select_cards("all of them", [DEBIT, SECOND_DEBIT, CREDIT])

    assert sorted(card.id for card in chosen.active) == ["credit", "debit", "debit-2"]


def test_a_blocked_card_is_never_picked_as_active_and_is_reported_as_named():
    chosen = select_cards("the credit one", [DEBIT, BLOCKED_CREDIT])

    assert chosen.active == ()
    assert [card.id for card in chosen.blocked] == ["credit"]


def test_a_blocked_card_named_by_its_last_four_is_reported_as_named():
    chosen = select_cards("ending 2290", [DEBIT, BLOCKED_CREDIT])

    assert chosen.active == ()
    assert [card.last_four for card in chosen.blocked] == ["2290"]


def test_everything_skips_blocked_cards():
    chosen = select_cards("all of them", [DEBIT, BLOCKED_CREDIT])

    assert [card.id for card in chosen.active] == ["debit"]
    assert chosen.blocked == ()


def test_naming_an_active_and_a_blocked_card_reports_both_groups():
    chosen = select_cards("debit and credit", [DEBIT, BLOCKED_CREDIT])

    assert [card.id for card in chosen.active] == ["debit"]
    assert [card.id for card in chosen.blocked] == ["credit"]


@pytest.mark.parametrize(
    ("not_text", "expected"), [(None, []), (3052, ["debit"]), (["credit"], ["credit"])]
)
def test_a_selection_that_is_not_text_is_read_as_its_text_and_never_raises(not_text, expected):
    assert active_ids(not_text) == expected


# --- phrases that exclude or limit a card never pick more cards than the caller meant ---


@pytest.mark.parametrize(
    "said",
    [
        "not the credit one, the debit one",
        "just the debit, keep the credit",
        "block the debit, the credit is with me",
        "everything is fine, just the debit and the credit",
        "only the debit and not the credit",
        "the debit but leave the credit",
        "except the credit",
        "don't block the debit",
        "not the debit",
        "block the credit, not the one ending 3052",
        "just 3052, keep 7716",
        "the debit credit",
        "3052 7716",
        "just the debit and the credit",
    ],
)
def test_a_phrase_that_excludes_or_names_two_cards_loosely_picks_nothing(said):
    chosen = select_cards(said, TWO_CARDS)

    assert chosen.active == () and chosen.blocked == ()


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("just the debit", ["debit"]),
        ("only the credit one", ["credit"]),
    ],
)
def test_limiting_words_beside_a_single_card_still_pick_that_card_alone(said, expected):
    assert active_ids(said) == expected


@pytest.mark.parametrize(
    "said",
    [
        "block everything",
        "block all",
        "all my cards",
        "all of them",
        "both",
        "debit and credit",
        "everything",
        "every card",
        "7716 and 3052",
        "block them all",
    ],
)
def test_clear_answers_for_both_cards_still_pick_both(said):
    assert sorted(active_ids(said)) == ["credit", "debit"]


@pytest.mark.parametrize(
    "said",
    [
        "everything is fine, the debit",
        "that is all, the debit",
        "each of the payments was fine, the credit",
        "all is well, just the debit",
        "everything looks fine",
    ],
)
def test_everything_or_each_inside_an_unrelated_phrase_is_not_the_answer(said):
    assert len(active_ids(said)) <= 1


def test_the_every_card_request_must_be_the_whole_utterance():
    assert EVERY_CARD_REQUEST.match("block everything")
    assert not EVERY_CARD_REQUEST.match("everything is fine, the debit")
    assert not EVERY_CARD_REQUEST.match("each of the payments")


# --- more than one card only for an all-word naming no card, or a plain "X and Y" ---

ALL_WORD_WITH_AN_EXCEPTION_OR_CORRECTION = [
    "block all of them but the one in my wallet",
    "all of them apart from the one I still have",
    "block all cards bar one",
    "both, I mean the first",
    "both, er, the second",
    "both of them, well, one of them",
    "all of them, sorry I mean the blue one",
    "every card, um, the older one",
    "all of them? I lost one",
]


@pytest.mark.parametrize("said", ALL_WORD_WITH_AN_EXCEPTION_OR_CORRECTION)
def test_an_all_word_followed_by_anything_else_selects_nothing(said):
    chosen = select_cards(said, TWO_CARDS)

    assert chosen.active == () and chosen.blocked == ()


@pytest.mark.parametrize(
    "said",
    [
        "please both",
        "yes, all of them",
        "block all",
        "just block everything",
        "both cards",
        "all cards",
        "them all",
        "all of them please",
        "both too",
        "all my cards as well",
        "both of them.",
    ],
)
def test_an_all_phrase_with_only_the_allowed_lead_and_tail_selects_both(said):
    assert sorted(active_ids(said)) == ["credit", "debit"]


NAMES_ONE_CARD_BUT_LOOKS_LIKE_BOTH = [
    "no to the credit and yes to the debit",
    "debit and credit no",
    "debit and credit? no, debit",
    "3052 and 7716 no",
    "the debit and the credit is fine",
    "the debit and the credit can stay",
    "the debit, and credit is ok",
    "block the debit and hold the credit",
    "both? I mean the debit",
    "both, sorry, the debit one",
    "all of them, well, the debit",
    "debit and credit nahi",
    "debit and credit nahin",
    "debit and credit mat",
]


@pytest.mark.parametrize("said", NAMES_ONE_CARD_BUT_LOOKS_LIKE_BOTH)
def test_a_phrase_that_asks_for_one_card_never_selects_both(said):
    assert len(active_ids(said)) < 2


@pytest.mark.parametrize("said", NAMES_ONE_CARD_BUT_LOOKS_LIKE_BOTH)
def test_a_loose_phrase_naming_both_cards_selects_nothing_so_the_cards_are_listed_again(said):
    chosen = select_cards(said, TWO_CARDS)

    assert chosen.active == () and chosen.blocked == ()


@pytest.mark.parametrize(
    "said",
    [
        "both",
        "all of them",
        "all my cards",
        "block all",
        "block everything",
        "every card",
        "debit and credit",
        "credit and debit",
        "3052 and 7716",
        "3052 and 7716 please",
        "block the debit and the credit",
        "the debit card and the credit card too",
        "debit and credit as well",
        "the debit and the credit both",
        "block the credit card and the debit card please",
        "ending 3052 and ending 7716",
    ],
)
def test_the_unambiguous_requests_for_every_card_still_select_both(said):
    assert sorted(active_ids(said)) == ["credit", "debit"]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("the credit one", ["credit"]),
        ("just the debit", ["debit"]),
        ("ending 3052", ["debit"]),
        ("the debit card please", ["debit"]),
    ],
)
def test_one_specific_card_without_a_negation_still_selects_that_card(said, expected):
    assert active_ids(said) == expected


def test_everything_inside_a_longer_phrase_with_a_card_selects_nothing():
    assert active_ids("everything is fine, just the debit") == []


def test_an_all_word_beside_a_specific_card_selects_nothing():
    assert active_ids("all of them, the debit") == []
    assert active_ids("both 3052") == []


# (phrase, how many different cards it asks for)
PHRASES_AND_THE_CARDS_THEY_ASK_FOR = [
    ("both", 2),
    ("all of them", 2),
    ("all my cards", 2),
    ("block all", 2),
    ("block everything", 2),
    ("every card", 2),
    ("debit and credit", 2),
    ("3052 and 7716", 2),
    ("3052 and 7716 please", 2),
    ("block the debit and the credit too", 2),
    ("the credit one", 1),
    ("just the debit", 1),
    ("ending 3052", 1),
    ("the debit card please", 1),
    ("only the credit one", 1),
    ("everything is fine, just the debit", 1),
    ("no to the credit and yes to the debit", 1),
    ("debit and credit no", 0),
    ("debit and credit? no, debit", 1),
    ("3052 and 7716 no", 0),
    ("the debit and the credit is fine", 0),
    ("the debit and the credit can stay", 0),
    ("the debit, and credit is ok", 0),
    ("block the debit and hold the credit", 1),
    ("both? I mean the debit", 1),
    ("both, sorry, the debit one", 1),
    ("all of them, well, the debit", 1),
    ("debit and credit nahi", 0),
    ("not the credit one, the debit one", 1),
    ("just the debit, keep the credit", 1),
    ("block the debit, the credit is with me", 1),
    ("don't block the debit", 0),
    ("except the credit", 1),
    ("the debit credit", 0),
    ("3052 7716", 0),
    ("that is all, the debit", 1),
    ("each of the payments was fine, the credit", 1),
    ("the one ending 1234", 0),
    ("the green one", 0),
    ("", 0),
    ("block all of them but the one in my wallet", 0),
    ("all of them apart from the one I still have", 0),
    ("block all cards bar one", 0),
    ("both, I mean the first", 0),
    ("both, er, the second", 0),
    ("both of them, well, one of them", 0),
    ("all of them, sorry I mean the blue one", 0),
    ("every card, um, the older one", 0),
    ("all of them? I lost one", 0),
]
ALLOWED_TO_SELECT_TWO = {
    "both",
    "all of them",
    "all my cards",
    "block all",
    "block everything",
    "every card",
    "debit and credit",
    "3052 and 7716",
    "3052 and 7716 please",
    "block the debit and the credit too",
}


@pytest.mark.parametrize(("said", "asked_for"), PHRASES_AND_THE_CARDS_THEY_ASK_FOR)
def test_a_phrase_never_selects_more_cards_than_it_positively_names(said, asked_for):
    assert len(active_ids(said)) <= asked_for


@pytest.mark.parametrize(("said", "_"), PHRASES_AND_THE_CARDS_THEY_ASK_FOR)
def test_two_cards_are_only_ever_selected_for_an_all_word_or_a_plain_x_and_y(said, _):
    if len(active_ids(said)) == 2:
        assert said in ALLOWED_TO_SELECT_TWO


# --- a card type and a card number together name a card only when they agree ---

DIYA_DEBIT = Card(id="diya-debit", account_id="b", type=CardType.DEBIT, last_four="6183")


@pytest.mark.parametrize(
    "said", ["credit and 3052", "credit 7716 and debit", "the credit one ending 3052"]
)
def test_a_card_type_that_clashes_with_a_spoken_last_four_selects_nothing(said):
    chosen = select_cards(said, TWO_CARDS)

    assert chosen.active == () and chosen.blocked == ()


def test_a_type_and_the_last_four_of_that_same_card_select_it():
    assert active_ids("debit 6183", [DIYA_DEBIT]) == ["diya-debit"]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("the debit and the credit", ["credit", "debit"]),
        ("7716 and 3052", ["credit", "debit"]),
        ("I don't want the debit", []),
        ("keep the credit", []),
    ],
)
def test_phrases_that_agree_or_that_refuse_a_card_select_only_what_they_positively_name(
    said, expected
):
    assert sorted(active_ids(said)) == expected
