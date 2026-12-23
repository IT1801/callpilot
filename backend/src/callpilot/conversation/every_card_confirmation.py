import re

from callpilot.conversation.negation import is_negated, straighten_apostrophes

YES_WORDS = frozenset({"yes", "yeah", "yep", "yup", "sure", "okay", "ok", "haan", "ji"})
YES_PHRASE = re.compile(r"\b(?:go ahead|please do)\b")
EVERY_CARD_WORDS = frozenset({"both", "all", "them"})
FILLER_WORDS = frozenset({"please", "block", "of", "cards", "the"})


def is_clear_yes_to_every_card(text: str) -> bool:
    """With several cards pending, a yes needs a real yes-word or "go ahead" / "please do".

    Every other word must be "both", "all", "them" or a filler. Anything else, such as "it",
    "one", "lost", a card type, a number, a question or a negation, makes the answer unclear.
    A bare "do", "go", "ahead" or "them" is never a yes.
    """
    lowered = straighten_apostrophes(text.lower())
    if is_negated(lowered) or "?" in lowered:
        return False
    without_phrases = YES_PHRASE.sub(" ", lowered)
    words = set(re.findall(r"[a-z0-9']+", without_phrases))
    says_yes = without_phrases != lowered or bool(words & YES_WORDS)
    return says_yes and words <= YES_WORDS | EVERY_CARD_WORDS | FILLER_WORDS
