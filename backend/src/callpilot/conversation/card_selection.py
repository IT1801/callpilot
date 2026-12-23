import re
from collections.abc import Sequence
from dataclasses import dataclass

from callpilot.banking.cards import is_active
from callpilot.banking.models import Card, CardType
from callpilot.conversation.negation import is_negated, straighten_apostrophes

_LEADING = r"(?:(?:please|yes|just\s+block|block)[\s,]+)*"
_EVERY_CARD = (
    r"(?:both(?:\s+of\s+them|\s+cards)?|all(?:\s+of\s+them|\s+my\s+cards|\s+cards)?"
    r"|every\s+card|everything|them\s+all)"
)
_TRAILING = r"(?:[\s,]+(?:cards|of\s+them|please|too|as\s+well))*"
EVERY_CARD_REQUEST = re.compile(rf"^\W*{_LEADING}{_EVERY_CARD}{_TRAILING}\W*$")
ANY_ALL_WORD = re.compile(r"\b(?:both|all|every|everything|each)\b|\bthem\s+all\b", re.IGNORECASE)
EXCLUDING_WORDS = re.compile(r"\b(?:keep|except|leave|without|besides|other\s+than)\b")
_CARD = r"(?:debit|credit|\d{4})"
_ONE_CARD = rf"(?:the\s+|my\s+)?(?:ending\s+)?{_CARD}(?:\s+card)?"
TWO_CARDS_NAMED_PLAINLY = re.compile(
    rf"^\s*(?:please\s+)?(?:block\s+)?{_ONE_CARD}\s+(?:and\s+|&\s*){_ONE_CARD}"
    r"(?:\s+(?:too|as\s+well|cards|both|please))*[.!\s]*$"
)
SPACED_DIGITS = re.compile(r"(?<=\d)[\s-]+(?=\d)")
FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")


@dataclass(frozen=True)
class CardSelection:
    """The caller's pick: the active cards chosen, and any already-blocked cards they named."""

    active: tuple[Card, ...] = ()
    blocked: tuple[Card, ...] = ()


def select_cards(selection: object, cards: Sequence[Card]) -> CardSelection:
    """Matches the caller's words to their cards, choosing fewer cards whenever it is unsure.

    More than one card is chosen only for an all-word that names no specific card, or for two
    cards named in a plain "X and Y" shape. Anything else that names several cards chooses none,
    so the agent lists the cards again. A card type that contradicts the spoken last four digits
    also chooses none. The model sees no card data before the caller is fully
    verified and never needs to read card numbers back.
    """
    text = SPACED_DIGITS.sub("", straighten_apostrophes(str(selection).lower()))
    if is_negated(text) or EXCLUDING_WORDS.search(text):
        return CardSelection()
    if EVERY_CARD_REQUEST.match(text):
        return CardSelection(active=tuple(card for card in cards if is_active(card)))
    if _type_disagrees_with_digits(text, cards):
        return CardSelection()
    mentions = _mentioned_last_fours(text) or _mentioned_types(text)
    is_plain_pair = len(mentions) == 2 and TWO_CARDS_NAMED_PLAINLY.match(text)
    if not is_plain_pair and (len(mentions) > 1 or ANY_ALL_WORD.search(text)):
        return CardSelection()
    named = _named_cards(text, cards)
    return CardSelection(
        active=_only_unambiguous_types([card for card in named if is_active(card)]),
        blocked=tuple(card for card in named if not is_active(card)),
    )


def _type_disagrees_with_digits(text: str, cards: Sequence[Card]) -> bool:
    spoken_types = _mentioned_types(text)
    spoken_last_fours = _mentioned_last_fours(text)
    if not (spoken_types and spoken_last_fours):
        return False
    types_of_digit_cards = {card.type for card in cards if card.last_four in spoken_last_fours}
    return types_of_digit_cards != spoken_types


def _mentioned_last_fours(text: str) -> set[str]:
    return set(FOUR_DIGITS.findall(text))


def _mentioned_types(text: str) -> set[CardType]:
    return {card_type for card_type in CardType if re.search(rf"\b{card_type.value}\b", text)}


def _named_cards(text: str, cards: Sequence[Card]) -> list[Card]:
    last_fours = _mentioned_last_fours(text)
    if last_fours:
        return [card for card in cards if card.last_four in last_fours]
    types = _mentioned_types(text)
    return [card for card in cards if card.type in types]


def _only_unambiguous_types(active: list[Card]) -> tuple[Card, ...]:
    types = [card.type for card in active]
    return tuple(card for card in active if types.count(card.type) == 1)
