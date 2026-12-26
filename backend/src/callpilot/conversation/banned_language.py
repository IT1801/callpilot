import re

BANNED_PHRASES = (
    "legal action", "legal notice", "lawsuit", "police", "defaulter", "seize", "seizure",
    "arrest", "jail", "court", "family", "relative", "relatives", "neighbour", "neighbours",
    "neighbor", "neighbors", "colleague", "colleagues", "employer", "shame",
)  # fmt: skip
BANNED_LANGUAGE = re.compile(r"\b(?:" + "|".join(BANNED_PHRASES) + r")\b", re.IGNORECASE)

SAFE_REPLY = (
    "I'm sorry, I can't help with that on this call. Would you like me to connect you to a person?"
)


def contains_banned_language(text: str) -> bool:
    return BANNED_LANGUAGE.search(text) is not None
