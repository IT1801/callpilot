"""Seeds the rows the Card security page reads: calls, card blocks and audit events."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.banking.models import Card, CardBlock, CardBlockReason, CardStatus
from callpilot.conversation.models import Call, Speaker, Turn
from tests.support import START_OF_DAY_UTC, FakeClock


def add_call(
    engine: Engine,
    call_id: str,
    customer_id: str = "cust-diya",
    card_block_intent: CardBlockReason | None = None,
) -> None:
    with Session(engine) as db:
        db.add(
            Call(
                id=call_id,
                customer_id=customer_id,
                started_at=START_OF_DAY_UTC,
                card_block_intent=card_block_intent,
            )
        )
        db.commit()


def add_turn(engine: Engine, call_id: str, speaker: Speaker, text: str) -> None:
    with Session(engine) as db:
        db.add(Turn(call_id=call_id, speaker=speaker, text=text, offset_ms=0))
        db.commit()


def add_block(
    engine: Engine,
    reference: str,
    call_id: str,
    customer_id: str,
    card_ids: Sequence[str],
    reason: CardBlockReason = CardBlockReason.LOST,
    blocked_at: datetime = START_OF_DAY_UTC,
) -> None:
    with Session(engine) as db:
        db.add(
            CardBlock(
                reference=reference,
                call_id=call_id,
                customer_id=customer_id,
                reason=reason,
                blocked_at=blocked_at,
            )
        )
        db.flush()
        for card_id in card_ids:
            card = db.get(Card, card_id)
            card.status = CardStatus.BLOCKED
            card.blocked_at = blocked_at
            card.block_reference = reference
            db.add(card)
        db.commit()


class AuditWriter:
    """Writes audit events through the real trail, each one a minute after the one before."""

    def __init__(self, engine: Engine):
        self.clock = FakeClock()
        self._trail = AuditTrail(engine, self.clock)

    def write(self, kind: str, call_id: str, **details: str) -> str:
        self.clock.advance(minutes=1)
        self._trail.record(kind, call_id, **details)
        return self.clock().isoformat()

    def verification_result(self, call_id: str, result: str) -> None:
        self.write("verification.result", call_id, result=result, items_checked="dob,last_four")

    def passcode_outcome(
        self, call_id: str, result: str, ends_verification: bool = False, send_number: int = 1
    ) -> None:
        self.write(
            "passcode.outcome",
            call_id,
            result=result,
            send_number=str(send_number),
            ends_verification=str(ends_verification).lower(),
        )


def minutes_after_start(minutes: int) -> datetime:
    return START_OF_DAY_UTC + timedelta(minutes=minutes)
