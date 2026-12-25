from dataclasses import asdict, dataclass

from callpilot.banking.models import CardBlockReason
from callpilot.escalation.models import EscalationReason

CARD_BLOCKED_LABEL = "Card blocked"
CARD_NOT_BLOCKED_LABEL = "Card not blocked"


@dataclass(frozen=True)
class HandoverTurn:
    speaker: str
    text: str


@dataclass(frozen=True)
class VerificationTimelineEntry:
    check: str
    result: str
    at_ist: str


@dataclass(frozen=True)
class CardBlockHandover:
    intent: CardBlockReason
    is_blocked: bool

    @property
    def status_label(self) -> str:
        return CARD_BLOCKED_LABEL if self.is_blocked else CARD_NOT_BLOCKED_LABEL


@dataclass(frozen=True)
class OutboundHandover:
    """For the supervisor only. It is never given to the summary writer."""

    campaign_name: str
    overdue_amount_label: str
    promise_status_label: str
    is_verified_for_loan: bool


@dataclass(frozen=True)
class HandoverContext:
    """Everything the supervisor is told about a call. The conversation fills it, already masked."""

    reason: EscalationReason
    tier: str
    last_turns: tuple[HandoverTurn, ...]
    verification_timeline: tuple[VerificationTimelineEntry, ...]
    agent_actions: tuple[str, ...]
    card_block: CardBlockHandover | None = None
    outbound: OutboundHandover | None = None


@dataclass(frozen=True)
class HandoverNarrative:
    reason_text: str
    ai_summary: str
    suggested_next_step: str


def stored_handover(context: HandoverContext) -> dict:
    return {
        "verification_timeline": [asdict(entry) for entry in context.verification_timeline],
        "agent_actions": list(context.agent_actions),
        "last_turns": [asdict(turn) for turn in context.last_turns],
        "card_block": _stored_card_block(context.card_block),
        "outbound": None if context.outbound is None else asdict(context.outbound),
    }


def _stored_card_block(card_block: CardBlockHandover | None) -> dict | None:
    if card_block is None:
        return None
    return {"intent": card_block.intent.value, "status_label": card_block.status_label}
