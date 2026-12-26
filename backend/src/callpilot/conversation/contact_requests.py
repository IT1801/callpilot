import re

from callpilot.conversation.negation import is_negated, straighten_apostrophes
from callpilot.conversation.outbound import ContactRequestKind

STOP_CALLING = re.compile(
    r"\bstop\s+(?:calling|ringing|phoning)\b"
    r"|\b(?:do\s+not|don't|dont)\s+(?:call|ring|phone)\s+(?:me|us|this\s+number|again|anymore)\b"
    r"|\bnever\s+(?:call|ring|phone)\s+me\b"
    r"|\bremove\s+my\s+(?:number|name)\b"
    r"|\bno\s+more\s+(?:calls|phone\s+calls)\b",
    re.IGNORECASE,
)
DISPUTE = re.compile(
    r"\bi\s+(?:do\s+)?dispute\b|\bi(?:'m|\s+am)\s+disputing\b|\bwe\s+dispute\b"
    r"|\bdisputing\s+this\b|\bthis\s+is\s+disputed\b",
    re.IGNORECASE,
)
FILLER_BEFORE_A_REQUEST = re.compile(
    r"\b(?:no|nope|nah|please|okay|ok|yes|yeah|hello|hey|look|listen)\b[,.]?", re.IGNORECASE
)
WORDS_CHECKED_FOR_NEGATION = 3


def explicit_contact_request(text: str) -> ContactRequestKind | None:
    """A narrow phrase list. A negation just before the phrase ("don't stop calling") blocks it."""
    straight = straighten_apostrophes(text)
    for pattern, kind in (
        (STOP_CALLING, ContactRequestKind.STOP_CALLING),
        (DISPUTE, ContactRequestKind.DISPUTE),
    ):
        match = pattern.search(straight)
        if match is not None and not _is_negated_before(straight, match.start()):
            return kind
    return None


def _is_negated_before(text: str, position: int) -> bool:
    words = FILLER_BEFORE_A_REQUEST.sub(" ", text[:position]).split()
    return is_negated(" ".join(words[-WORDS_CHECKED_FOR_NEGATION:]))


CALLBACK_REQUEST = re.compile(
    r"\bcall(?:\s+me)?\s*back\b|\bcallback\b|\bcall\s+me\s+later\b|\bring\s+me\s+back\b",
    re.IGNORECASE,
)


def asks_for_a_callback(text: str) -> bool:
    return CALLBACK_REQUEST.search(text) is not None
