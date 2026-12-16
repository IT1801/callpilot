import re
from enum import StrEnum


class ConsentAnswer(StrEnum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


class ConsentStep(StrEnum):
    AGREED = "agreed"
    REASK = "reask"
    REFUSED = "refused"
    REFUSED_AFTER_UNCLEAR = "refused_after_unclear"

    @property
    def is_refusal(self) -> bool:
        return self in (ConsentStep.REFUSED, ConsentStep.REFUSED_AFTER_UNCLEAR)


AFFIRMATIVE_WORDS = frozenset(
    {
        "yes",
        "yeah",
        "yep",
        "yup",
        "sure",
        "okay",
        "ok",
        "agree",
        "agreed",
        "haan",
        "han",
        "definitely",
        "absolutely",
        "correct",
        "fine",
    }
)
REFUSAL_WORDS = frozenset(
    {"no", "nope", "nah", "nahi", "nahin", "disagree", "refuse", "decline", "never"}
)
NEGATION_WORDS = frozenset(
    {
        "not",
        "dont",
        "don't",
        "cant",
        "can't",
        "cannot",
        "wont",
        "won't",
        "didnt",
        "didn't",
        "wouldnt",
        "wouldn't",
    }
)
UNCLEAR_PHRASES = (
    "not sure",
    "maybe",
    "i don't know",
    "i dont know",
    "can't hear",
    "cant hear",
    "cannot hear",
    "didn't catch",
    "didnt catch",
    "say again",
    "pardon",
)
AGREEING_IDIOMS = ("why not", "don't mind", "dont mind", "do not mind", "no problem", "go ahead")
APOSTROPHE_VARIANTS = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})


def classify_answer(text: str) -> ConsentAnswer:
    lowered = text.lower().translate(APOSTROPHE_VARIANTS)
    if any(phrase in lowered for phrase in UNCLEAR_PHRASES):
        return ConsentAnswer.UNCLEAR
    remaining, used_agreeing_idiom = _remove_agreeing_idioms(lowered)
    words = set(re.findall(r"[a-z']+", remaining))
    is_negated = bool(words & NEGATION_WORDS)
    says_no = is_negated or bool(words & REFUSAL_WORDS)
    says_yes = used_agreeing_idiom or (not is_negated and bool(words & AFFIRMATIVE_WORDS))
    if says_yes and says_no:
        return ConsentAnswer.UNCLEAR
    if says_no:
        return ConsentAnswer.NO
    if says_yes:
        return ConsentAnswer.YES
    return ConsentAnswer.UNCLEAR


def _remove_agreeing_idioms(text: str) -> tuple[str, bool]:
    found = any(idiom in text for idiom in AGREEING_IDIOMS)
    for idiom in AGREEING_IDIOMS:
        text = text.replace(idiom, " ")
    return text, found


def next_step(answer: ConsentAnswer, unclear_answers_so_far: int) -> ConsentStep:
    if answer is ConsentAnswer.YES:
        return ConsentStep.AGREED
    if answer is ConsentAnswer.NO:
        return ConsentStep.REFUSED
    if unclear_answers_so_far == 0:
        return ConsentStep.REASK
    return ConsentStep.REFUSED_AFTER_UNCLEAR
