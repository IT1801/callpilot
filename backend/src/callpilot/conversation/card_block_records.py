from collections.abc import Callable

from callpilot.audit.trail import AuditTrail
from callpilot.banking.card_blocks import CardBlockResult
from callpilot.banking.models import CardBlockReason
from callpilot.verification.passcode import PasscodeOutcome
from callpilot.verification.policy import Tier

SENT = "sent"
AUDIT_LABEL_BY_OUTCOME = {
    PasscodeOutcome.PASSED: "passed",
    PasscodeOutcome.WRONG: "wrong",
    PasscodeOutcome.EXPIRED: "expired",
    PasscodeOutcome.NO_CODE: "wrong",
}


class CardBlockRecords:
    """What a card-block call writes to the audit trail. Never a passcode or a card number."""

    def __init__(
        self,
        audit: AuditTrail,
        call_id: str,
        set_call_tier: Callable[[Tier], None],
        set_call_card_block_intent: Callable[[CardBlockReason], None],
    ):
        self._audit = audit
        self._call_id = call_id
        self._set_call_tier = set_call_tier
        self._set_call_card_block_intent = set_call_card_block_intent

    def card_block_requested(self, reason: CardBlockReason) -> None:
        self._audit.record("card_block.requested", self._call_id, reason=reason.value)
        self._set_call_card_block_intent(reason)

    def passcode_sent(self, send_number: int) -> None:
        self._record_passcode(SENT, send_number, ends_verification=False)

    def passcode_result(
        self, outcome: PasscodeOutcome, send_number: int, ends_verification: bool
    ) -> None:
        self._record_passcode(AUDIT_LABEL_BY_OUTCOME[outcome], send_number, ends_verification)

    def card_blocked(
        self, customer_id: str, reason: CardBlockReason, result: CardBlockResult
    ) -> None:
        for card in result.cards:
            self._audit.record(
                "card.blocked",
                self._call_id,
                customer_id=customer_id,
                card_type=card.card_type.value,
                last_four=card.last_four,
                reason=reason.value,
                reference=result.reference,
            )

    def card_block_failed(self, cause: str) -> None:
        self._audit.record("card_block.failed", self._call_id, cause=cause)

    def tier_reached(self, tier: Tier) -> None:
        self._set_call_tier(tier)

    def _record_passcode(self, result: str, send_number: int, ends_verification: bool) -> None:
        self._audit.record(
            "passcode.outcome",
            self._call_id,
            result=result,
            send_number=str(send_number),
            ends_verification=str(ends_verification).lower(),
        )
