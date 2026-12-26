import re

from callpilot.conversation.negation import straighten_apostrophes

CALL_PURPOSE_QUESTION = re.compile(
    r"\bwhy\s+(?:are|did|do|is)\s+(?:you|this)\s+(?:call|calling|ring|ringing)"
    r"|\bwhy\s+(?:the\s+)?call\b"
    r"|\bwhat(?:'s|\s+is)\s+this\s+(?:call\s+)?(?:about|regarding|for)\b"
    r"|\bwhat(?:'s|\s+is)\s+(?:the\s+)?(?:purpose|reason)\s+(?:of|for)\s+(?:this|the|your)\s+call"
    r"|\breason\s+for\s+(?:this|the|your)\s+call\b"
    r"|\bwhat\s+do\s+you\s+want\b",
    re.IGNORECASE,
)


def asks_why_we_are_calling(text: str) -> bool:
    """A narrow phrase list, so the purpose is never left to the model to answer."""
    return CALL_PURPOSE_QUESTION.search(straighten_apostrophes(text)) is not None
