"""is_plain_yes accepts only a yes plus the filler words the caller of it allows."""

import re

import pytest

from callpilot.conversation.confirmation import (
    PLAIN_YES_FILLER_WORDS,
    Confirmation,
    classify_card_block_confirmation,
    is_plain_yes,
)

PROMISE_FILLER = frozenset({"please", "thanks", "i", "will"})


def test_a_bare_yes_is_plain_even_with_no_filler_words():
    assert is_plain_yes("Yes!", frozenset()) is True


def test_a_word_in_the_given_filler_set_is_allowed_beside_the_yes():
    assert is_plain_yes("yes I will", PROMISE_FILLER) is True


def test_a_word_outside_the_given_filler_set_makes_the_yes_not_plain():
    assert is_plain_yes("yes my card", PROMISE_FILLER) is False


def test_the_same_words_are_plain_with_a_set_that_allows_them():
    assert is_plain_yes("yes my card", PLAIN_YES_FILLER_WORDS) is True


def test_an_unfinished_ending_is_never_plain_whatever_the_filler_set():
    assert is_plain_yes("yes and", PROMISE_FILLER | {"and"}) is False


def test_a_yes_with_something_extra_is_not_plain():
    assert is_plain_yes("yes but tomorrow", PROMISE_FILLER) is False


@pytest.mark.parametrize("phrase", ["go ahead", "that's right", "do it"])
def test_affirmative_phrases_count_as_a_plain_yes_without_any_filler(phrase):
    assert is_plain_yes(phrase, frozenset()) is True


def test_card_block_confirmation_still_treats_a_yes_with_extras_as_unclear():
    assert classify_card_block_confirmation("yes leave it") is Confirmation.UNCLEAR
    assert classify_card_block_confirmation("yes, please block it") is Confirmation.YES


HAAN_JI_ONLY = re.compile(r"\bhaan ji\b")


def test_a_custom_yes_phrase_is_plain_when_it_is_the_only_content():
    assert is_plain_yes("haan ji", frozenset(), HAAN_JI_ONLY) is True


def test_a_phrase_outside_the_custom_yes_phrases_is_not_plain():
    assert is_plain_yes("that's right", frozenset(), HAAN_JI_ONLY) is False


def test_the_default_yes_phrases_do_not_include_the_custom_ones():
    assert is_plain_yes("haan ji", frozenset()) is False


def test_a_custom_yes_phrase_with_an_unfinished_ending_is_not_plain():
    assert is_plain_yes("haan ji but", frozenset({"but"}), HAAN_JI_ONLY) is False
