import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.banking import accounts
from callpilot.dashboard.routes import SSE_HEADERS
from callpilot.telephony.ringer import SoftphoneRinger


class DeclineRequest(BaseModel):
    ticket: str


def build_softphone_router(engine: Engine, ringer: SoftphoneRinger) -> APIRouter:
    """No sign-in, like the demo call page: the single-use ring ticket is the credential."""
    router = APIRouter(prefix="/api/softphone", tags=["softphone"])

    @router.get("/events")
    async def stream_ring_events(
        customer_id: Annotated[str, Query(alias="customerId")],
    ) -> StreamingResponse:
        with Session(engine) as db:
            if accounts.find_customer(db, customer_id) is None:
                raise HTTPException(status_code=404, detail="Customer not found.")
        stream = _frames(ringer, customer_id)
        return StreamingResponse(stream, media_type="text/event-stream", headers=SSE_HEADERS)

    @router.post("/decline", status_code=204)
    def decline(body: DeclineRequest) -> Response:
        ringer.decline(body.ticket)
        return Response(status_code=204)

    return router


async def _frames(ringer: SoftphoneRinger, customer_id: str) -> AsyncIterator[str]:
    yield ": connected\n\n"
    async for event in ringer.listen(customer_id):
        if event is None:
            yield ": keepalive\n\n"
        else:
            yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
