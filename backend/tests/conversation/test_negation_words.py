"""Spotting a "no", "not", "never" or a contraction of one, in any spelling a transcript may use."""

import re

import pytest

from callpilot.conversation.negation import (
    is_negated,
    negated_form,
    straighten_apostrophes,
)


@pytest.mark.parametrize(
    "said",
    [
        "no",
        "nope",
        "nah",
        "not now",
        "never",
        "I cannot",
        "don't",
        "dont",
        "doesn't",
        "didn't",
        "didnt",
        "wouldn't",
        "wouldnt",
        "shouldn't",
        "couldn't",
        "can't",
        "cant",
        "won't",
        "isn't",
        "aren't",
        "haven't",
        "mustn't",
        "needn't",
        "ain't",
        "I wouldn’t block it",
        "isn’t",
        "NOT",
        "Don't",
        "nahi",
        "nahin",
        "mat",
        "debit and credit mat",
    ],
)
def test_words_that_say_no_are_negated(said):
    assert is_negated(said) is True


@pytest.mark.parametrize(
    "said",
    [
        "yes",
        "",
        "nothing",
        "knot",
        "know",
        "another",
        "notable",
        "matter",
        "matte",
        "nonstop",
        "I can confirm",
        "block it",
    ],
)
def test_words_that_only_contain_a_negation_are_not_negated(said):
    assert is_negated(said) is False


def test_a_curly_apostrophe_is_straightened():
    assert straighten_apostrophes("I wouldn’t") == "I wouldn't"


def test_text_without_a_curly_apostrophe_is_left_alone():
    assert straighten_apostrophes("I wouldn't") == "I wouldn't"


@pytest.mark.parametrize(
    "said",
    ["did not", "didn't", "didnt", "didn’t", "Did Not"],
)
def test_the_negated_form_of_an_auxiliary_matches_each_spelling(said):
    assert re.fullmatch(negated_form("did"), said, re.IGNORECASE)


@pytest.mark.parametrize("said", ["did", "do not", "didn", "did note"])
def test_the_negated_form_of_an_auxiliary_does_not_match_other_words(said):
    assert not re.fullmatch(negated_form("did"), said, re.IGNORECASE)
