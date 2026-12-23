from callpilot.escalation.handover import HandoverContext
from callpilot.escalation.models import EscalationReason


def is_urgent(context: HandoverContext) -> bool:
    """Urgent: a fraud review, or any handover on a card-block call that has not blocked the card."""
    if context.reason is EscalationReason.FRAUD_REVIEW:
        return True
    return context.card_block is not None and not context.card_block.is_blocked
