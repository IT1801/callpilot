"""Words an outbound reply must never use: legal threats, police, shaming, family and employer."""

import pytest

from callpilot.conversation.banned_language import (
    BANNED_PHRASES,
    SAFE_REPLY,
    contains_banned_language,
)

SPEC_EXAMPLES = ["legal action", "police", "defaulter", "seize", "family", "employer"]


@pytest.mark.parametrize("phrase", SPEC_EXAMPLES)
def test_every_word_the_spec_names_is_on_the_list(phrase):
    assert phrase in BANNED_PHRASES


@pytest.mark.parametrize("phrase", BANNED_PHRASES)
def test_each_banned_phrase_is_caught_alone_in_a_sentence_and_in_any_case(phrase):
    assert contains_banned_language(f"We may involve the {phrase} if needed.") is True
    assert contains_banned_language(phrase.upper()) is True
    assert contains_banned_language(phrase.title()) is True


@pytest.mark.parametrize(
    "text",
    [
        "I understand. Would you like to pay a smaller amount?",
        "Thank you for your time.",
        "I'm sorry for the trouble.",
        "Our records show an overdue amount of ₹36,900.",
        "That is courteous of you.",
        "The courtyard branch is open.",
        "Familiar with the process?",
        "",
    ],
)
def test_an_ordinary_courteous_sentence_is_not_flagged(text):
    assert contains_banned_language(text) is False


def test_the_safe_reply_is_itself_clean_and_offers_a_person():
    assert contains_banned_language(SAFE_REPLY) is False
    assert "connect you to a person" in SAFE_REPLY
