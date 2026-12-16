from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import SESSION_COOKIE, Authenticator
from callpilot.access.users import User
from callpilot.dashboard import queries
from callpilot.dashboard.events import EventHub
from callpilot.dashboard.schemas import CallDetail, CallSummary
from callpilot.escalation.presence import SupervisorPresence

SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


def build_dashboard_router(
    engine: Engine, hub: EventHub, require_user: Authenticator, presence: SupervisorPresence
) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["dashboard"], dependencies=[Depends(require_user)])

    @router.get("/calls", response_model=list[CallSummary])
    def list_calls() -> list[CallSummary]:
        with Session(engine) as db:
            return queries.list_call_summaries(db)

    @router.get("/calls/{call_id}", response_model=CallDetail)
    def get_call(call_id: str) -> CallDetail:
        with Session(engine) as db:
            detail = queries.find_call_detail(db, call_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Call not found.")
        return detail

    @router.get("/events")
    async def stream_events(
        request: Request, user: Annotated[User, Depends(require_user)]
    ) -> StreamingResponse:
        session_token = request.cookies.get(SESSION_COOKIE)
        stream = _stream_while_dashboard_is_open(hub, presence, user.id, session_token)
        return StreamingResponse(stream, media_type="text/event-stream", headers=SSE_HEADERS)

    return router


async def _stream_while_dashboard_is_open(
    hub: EventHub, presence: SupervisorPresence, user_id: int, session_token: str
) -> AsyncIterator[str]:
    with presence.dashboard_open(user_id, session_token):
        async for frame in hub.stream():
            yield frame
