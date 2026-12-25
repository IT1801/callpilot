"""The yes to a promise read-back must be a plain yes: anything else is a no or unclear, never a yes."""

import pytest

from callpilot.conversation.confirmation import (
    Confirmation,
    classify_promise_confirmation,
)


@pytest.mark.parametrize(
    "answer",
    [
        "yes",
        "Yes.",
        "yeah",
        "yep",
        "okay",
        "correct",
        "yes that's right",
        "yes please",
        "yes thank you",
        "yes it is",
        "yes I will",
        "sure",
        "absolutely",
    ],
)
def test_a_plain_yes_is_a_yes(answer):
    assert classify_promise_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize(
    "answer", ["no", "No.", "nope", "no that's wrong", "that's not right", "no thanks", "don't"]
)
def test_a_no_is_a_no(answer):
    assert classify_promise_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "hmm",
        "what",
        "can you repeat that",
        "is that the full amount?",
        "yes but I may be late",
        "yes and also",
        "yes leave it",
        "okay I'll call back",
        "wait a moment",
        "I think so maybe",
        "not sure",
        "yeah right",
        "yes tomorrow",
        "yes, ten thousand",
    ],
)
def test_anything_that_is_not_a_plain_yes_or_no_is_unclear(answer):
    assert classify_promise_confirmation(answer) is Confirmation.UNCLEAR


def test_a_yes_with_a_condition_is_never_a_yes():
    for answer in ("yes but", "yes if it is", "yes however"):
        assert classify_promise_confirmation(answer) is not Confirmation.YES


@pytest.mark.parametrize(
    "answer",
    [
        "that's right",
        "that is right",
        "That's right.",
        "haan",
        "haan ji",
        "ji haan",
        "go ahead",
        "correct",
    ],
)
def test_a_bare_confirmation_phrase_without_the_word_yes_is_a_yes(answer):
    assert classify_promise_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize(
    "answer",
    [
        "yes block it",
        "block it",
        "yes pay 6000",
        "correct but wait",
        "haan ji but",
        "please now",
        "is that right?",
    ],
)
def test_a_confirmation_phrase_with_anything_extra_or_a_question_is_unclear(answer):
    assert classify_promise_confirmation(answer) is Confirmation.UNCLEAR


def test_that_is_not_right_is_a_no():
    assert classify_promise_confirmation("that is not right") is Confirmation.NO
