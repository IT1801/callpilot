from typing import Annotated

from fastapi import APIRouter, Query

from callpilot.clock import as_utc
from callpilot.conversation.masking import mask_phone
from callpilot.dashboard.schemas import OutboxMessageOut
from callpilot.messaging.outbox import DevOutbox, OutboxMessage


def build_dev_router(outbox: DevOutbox) -> APIRouter:
    router = APIRouter(prefix="/api/dev", tags=["dev"])

    @router.get("/outbox", response_model=list[OutboxMessageOut])
    def list_outbox(
        customer_id: Annotated[str, Query(alias="customerId")],
    ) -> list[OutboxMessageOut]:
        return [_to_out(message) for message in outbox.newest_first(customer_id)]

    return router


def _to_out(message: OutboxMessage) -> OutboxMessageOut:
    return OutboxMessageOut(
        id=message.id,
        to_masked_phone=mask_phone(message.to_phone),
        body=message.body,
        sent_at=as_utc(message.sent_at),
    )
