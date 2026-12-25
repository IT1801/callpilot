import re
from enum import StrEnum

from callpilot.conversation.negation import (
    CONTRACTED_NEGATION,
    is_negated,
    straighten_apostrophes,
)

AFFIRMATIVE_WORDS = frozenset(
    {
        "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "confirm", "confirmed",
        "proceed", "absolutely", "definitely",
    }
)  # fmt: skip
AFFIRMATIVE_PHRASES = ("go ahead", "do it", "block it", "please do")
AFFIRMATIVE_PHRASE = re.compile(r"\b(?:" + "|".join(AFFIRMATIVE_PHRASES) + r")\b")
PLAIN_YES_PHRASE = re.compile(
    r"\b(?:"
    + "|".join((*AFFIRMATIVE_PHRASES, "i want that", "that's right", "that's the one"))
    + r")\b"
)
UNFINISHED_ENDING = re.compile(r"\b(?:and|so|but)\W*$")
PLAIN_YES_FILLER_WORDS = frozenset(
    {
        "please", "block", "it", "my", "the", "card", "now", "that", "that's", "one", "i",
        "thanks", "thank", "you", "right", "away", "quickly", "and", "go", "ahead", "do",
        "haan", "ji",
    }
)  # fmt: skip
PROMISE_PLAIN_YES_FILLER_WORDS = frozenset(
    {
        "please", "it", "my", "the", "now", "that", "that's", "one", "i", "thanks", "thank",
        "you", "right", "is", "will", "and", "haan", "ji",
    }
)  # fmt: skip
PROMISE_PLAIN_YES_PHRASE = re.compile(
    r"\b(?:go ahead|do it|please do|i want that|that's right|that is right|that's the one"
    r"|haan ji|ji haan)\b"
)
PROMISE_BARE_YES_ANCHOR = re.compile(r"\b(?:that's right|that is right|correct|haan)\b")
PUTTING_OFF_WORDS = frozenset({"cancel", "stop", "later"})
DOUBTFUL_WORDS = frozenset(
    {"what", "why", "how", "when", "which", "where", "who", "but", "first", "or"}
)
HESITATION_WORDS = frozenset(
    {
        "hang", "moment", "second", "seconds", "sec", "secs", "minute", "minutes", "wait", "hold",
        "think", "check", "actually", "guess", "hmm", "hmmm", "um", "umm", "uh", "uhh", "maybe",
    }
)  # fmt: skip
HESITATION_PHRASES = ("not sure",)
RETRACTION_WORDS = frozenset(
    {"forget", "nevermind", "scratch", "kidding", "found", "tomorrow", "ruko", "rehne", "na", "naa"}
)  # fmt: skip
RETRACTION_PHRASES = ("never mind", "yeah right", "other one")
QUESTION_OPENERS = frozenset(
    {
        "is", "are", "can", "could", "will", "would", "should", "do", "does", "what", "which",
        "how", "why",
    }
)  # fmt: skip
CONFIRMATION_WORD_LIMIT = 10
REPEAT_REQUEST = re.compile(
    r"\b(repeat|again|once more|say that|read (?:it|that|the)|slowly|didn['’]?t (?:catch|get))\b",
    re.IGNORECASE,
)
NEGATED_AFFIRMATION = re.compile(
    rf"\b(?:{CONTRACTED_NEGATION}|not|never|cannot)\s+(?:block|do|go)\b"
    rf"|\bno,?\s+(?:{CONTRACTED_NEGATION}|not)\b|\bplease\s+(?:{CONTRACTED_NEGATION}|not)\b",
    re.IGNORECASE,
)


class Confirmation(StrEnum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


def classify_confirmation(text: str) -> Confirmation:
    """YES only for a clear affirmative; anything uncertain is UNCLEAR, never YES."""
    lowered = straighten_apostrophes(text.lower())
    words = re.findall(r"[a-z']+", lowered)
    if _is_negated_affirmation(text):
        return Confirmation.NO
    if _is_unsure(words, lowered, text):
        return Confirmation.UNCLEAR
    if _is_retracting(words, lowered) and _is_affirmative(words, lowered):
        return Confirmation.UNCLEAR
    if _is_negative(words, lowered):
        return Confirmation.UNCLEAR if _is_affirmative(words, lowered) else Confirmation.NO
    if not _is_affirmative(words, lowered):
        return Confirmation.UNCLEAR
    is_plain = len(words) <= CONFIRMATION_WORD_LIMIT and not DOUBTFUL_WORDS & set(words)
    return Confirmation.YES if is_plain else Confirmation.UNCLEAR


def classify_card_block_confirmation(text: str) -> Confirmation:
    """For "shall I block it?": a YES must also be only yes-words, plain yes phrases and fillers.

    Anything else beside a yes, such as "yes leave it" or "ok I'll call back", is UNCLEAR.
    """
    answer = classify_confirmation(text)
    if answer is Confirmation.YES and not is_plain_yes(text, PLAIN_YES_FILLER_WORDS):
        return Confirmation.UNCLEAR
    return answer


def classify_promise_confirmation(text: str) -> Confirmation:
    """For the read-back of a promise to pay: a YES must also be only yes-words and fillers."""
    answer = classify_confirmation(text)
    if answer is Confirmation.YES:
        is_plain = is_plain_yes(text, PROMISE_PLAIN_YES_FILLER_WORDS, PROMISE_PLAIN_YES_PHRASE)
        return Confirmation.YES if is_plain else Confirmation.UNCLEAR
    if answer is Confirmation.UNCLEAR and _is_a_bare_promise_yes(text):
        return Confirmation.YES
    return answer


def _is_a_bare_promise_yes(text: str) -> bool:
    """ "That's right", "correct", "haan ji" and the like: only the yes phrase and fillers."""
    lowered = straighten_apostrophes(text.lower())
    words = re.findall(r"[a-z']+", lowered)
    if not words or _is_unsure(words, lowered, text) or _is_negative(words, lowered):
        return False
    if PROMISE_BARE_YES_ANCHOR.search(lowered) is None:
        return False
    return is_plain_yes(text, PROMISE_PLAIN_YES_FILLER_WORDS, PROMISE_PLAIN_YES_PHRASE)


def is_plain_yes(
    text: str, filler_words: frozenset[str], yes_phrases: re.Pattern = PLAIN_YES_PHRASE
) -> bool:
    lowered = straighten_apostrophes(text.lower())
    if UNFINISHED_ENDING.search(lowered):
        return False
    remaining = set(re.findall(r"[a-z']+", yes_phrases.sub(" ", lowered)))
    return remaining <= AFFIRMATIVE_WORDS | filler_words


def _is_unsure(words: list[str], lowered: str, text: str) -> bool:
    return (
        _is_hesitant(words, lowered)
        or _opens_with_question(words, lowered)
        or "?" in text
        or asks_to_repeat(text)
    )


def _is_retracting(words: list[str], lowered: str) -> bool:
    return any(word in RETRACTION_WORDS for word in words) or any(
        phrase in lowered for phrase in RETRACTION_PHRASES
    )


def _is_negative(words: list[str], lowered: str) -> bool:
    return is_negated(lowered) or any(word in PUTTING_OFF_WORDS for word in words)


def _is_affirmative(words: list[str], lowered: str) -> bool:
    return any(word in AFFIRMATIVE_WORDS for word in words) or (
        AFFIRMATIVE_PHRASE.search(lowered) is not None
    )


def _is_hesitant(words: list[str], lowered: str) -> bool:
    return any(word in HESITATION_WORDS for word in words) or any(
        phrase in lowered for phrase in HESITATION_PHRASES
    )


def _opens_with_question(words: list[str], lowered: str) -> bool:
    if not words or AFFIRMATIVE_PHRASE.match(lowered.lstrip()):
        return False
    return words[0] in QUESTION_OPENERS


def _is_negated_affirmation(text: str) -> bool:
    return NEGATED_AFFIRMATION.search(straighten_apostrophes(text)) is not None


def asks_to_repeat(text: str) -> bool:
    return REPEAT_REQUEST.search(text) is not None
