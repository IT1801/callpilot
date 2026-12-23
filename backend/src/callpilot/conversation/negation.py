import re

APOSTROPHES = "'’"
CONTRACTED_NEGATION = (
    r"(?:\w+n['’]t|(?:aren|isn|wasn|weren|don|doesn|didn|won|wouldn|shouldn|couldn|can|hasn"
    r"|haven|hadn|mustn|needn)t)"
)
NEGATING_PATTERN = rf"\b(?:{CONTRACTED_NEGATION}|cannot|not|no|nope|nah|never|nahi|nahin|mat)\b"
NEGATING = re.compile(NEGATING_PATTERN, re.IGNORECASE)


def is_negated(text: str) -> bool:
    """True when the words say no, not, never or any contraction like "don't" or "wouldnt"."""
    return NEGATING.search(text) is not None


def straighten_apostrophes(text: str) -> str:
    return text.replace("’", "'")


def negated_form(auxiliary: str) -> str:
    """A pattern for "did not", "didn't", "didnt" and the curly-apostrophe spelling."""
    return rf"(?:{auxiliary}\s+not|{auxiliary}n['’]?t)"
