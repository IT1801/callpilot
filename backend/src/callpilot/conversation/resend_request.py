import re

from callpilot.conversation.negation import negated_form

RESEND_REQUEST = re.compile(
    r"\b(?:"
    rf"(?:{negated_form('did')}|{negated_form('have')}|never)\s+(?:\w+\s+)?"
    r"(?:arrive|arrived|get|got|receive|received|come|came)"
    r"|not\s+(?:received|arrived)"
    r"|send\s+(?:it\s+)?(?:again|another)"
    r"|new\s+code"
    r"|resend"
    r")\b",
    re.IGNORECASE,
)
DECLINES_A_NEW_CODE = re.compile(
    rf"\b{negated_form('do')}\s+(?:want|need|send)\b|\bno need\b", re.IGNORECASE
)
PERSON_REQUEST = re.compile(
    r"\b(?:person|human|agent|someone|supervisor)\b|\bconnect me\b|\b(?:speak|talk)\s+(?:to|with)\b",
    re.IGNORECASE,
)
NARROW_PERSON_REQUEST = re.compile(
    r"\b(?:person|human|agent|supervisor|representative|manager)\b|\bconnect me\b"
    r"|\b(?:speak|talk)\s+(?:to|with)\b|\btransfer me\b|\bput me through\b"
    r"|\bhelp from someone\b|\bsomeone who can help\b"
    r"|\b(?:need|want|get me|find me)\s+(?:someone|somebody|a person|a human|an agent)\b",
    re.IGNORECASE,
)
MISHEARD_THE_AGENT = re.compile(
    r"\b(?:what|that)\s+you\s+(?:said|say|meant)\b"
    rf"|\b{negated_form('did')}\s+(?:quite\s+)?(?:get|catch|hear|understand)\s+(?:that|what)\b"
    r"(?!\s+(?:code|text|message|sms|one)\b)"
    r"|\b(?:pardon|come\s+again|say\s+(?:that\s+)?again|what\s+was\s+that)\b"
    r"|\bsorry\s*(?:\?|,?\s+what\b)",
    re.IGNORECASE,
)


def asks_for_a_person(text: str) -> bool:
    return PERSON_REQUEST.search(text) is not None


def asks_for_a_person_outright(text: str) -> bool:
    """A person request that cannot be a side remark, such as "someone stole it"."""
    return NARROW_PERSON_REQUEST.search(text) is not None


def asks_for_a_new_code(text: str) -> bool:
    """True when the caller says the code never came or asks for another, even if they open with no."""
    return (
        RESEND_REQUEST.search(text) is not None
        and DECLINES_A_NEW_CODE.search(text) is None
        and MISHEARD_THE_AGENT.search(text) is None
    )
