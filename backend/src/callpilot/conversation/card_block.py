import re
from collections.abc import Sequence
from dataclasses import dataclass

from callpilot.banking.card_blocks import BlockedCard
from callpilot.banking.models import CardBlockReason, CardType

REASON_WORDS = {
    "lost": CardBlockReason.LOST,
    "stolen": CardBlockReason.STOLEN,
    "suspected_fraud": CardBlockReason.SUSPECTED_FRAUD,
    "fraud": CardBlockReason.SUSPECTED_FRAUD,
    "misuse": CardBlockReason.SUSPECTED_FRAUD,
}
CHARACTERS_PER_GROUP = 4
REFERENCE_PREFIX_LENGTH = len("REF-")


@dataclass
class CardBlockRequest:
    """What the caller asked for on this call, and where the block has got to."""

    reason: CardBlockReason
    card_ids: tuple[str, ...] = ()
    card_label: str = ""
    unclear_confirmations: int = 0
    reference: str | None = None
    reference_repeats: int = 0
    fraud_review_offered_on_utterance: int | None = None

    @property
    def fraud_review_offered(self) -> bool:
        return self.fraud_review_offered_on_utterance is not None


def parse_card_block_reason(value: object) -> CardBlockReason | None:
    key = re.sub(r"[\s-]+", "_", str(value).strip().lower())
    return REASON_WORDS.get(key)


def describe_card(card_type: CardType, last_four: str) -> str:
    return f"{card_type.value} card ending {last_four}"


def describe_blocked(card: BlockedCard) -> str:
    return describe_card(card.card_type, card.last_four)


def join_descriptions(descriptions: Sequence[str]) -> str:
    return " and your ".join(descriptions)


def spoken_reference(reference: str) -> str:
    body = reference[REFERENCE_PREFIX_LENGTH:]
    groups = [body[i : i + CHARACTERS_PER_GROUP] for i in range(0, len(body), CHARACTERS_PER_GROUP)]
    return ", ".join(" ".join(group) for group in groups)
