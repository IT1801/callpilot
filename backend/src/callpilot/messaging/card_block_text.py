from collections.abc import Sequence
from datetime import datetime

from callpilot.clock import IST, as_utc

BLOCKED_AT_FORMAT = "%d %b %Y, %H:%M IST"


def card_block_text(cards: Sequence[str], blocked_at: datetime, reference: str) -> str:
    """The confirmation text. `cards` are descriptions like "debit card ending 7731"."""
    verb = "was" if len(cards) == 1 else "were"
    when = as_utc(blocked_at).astimezone(IST).strftime(BLOCKED_AT_FORMAT)
    return f"Nova Bank: your {' and '.join(cards)} {verb} blocked at {when}. Reference {reference}."
