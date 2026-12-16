from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import Authenticator
from callpilot.dashboard import queries
from callpilot.dashboard.events import EventHub
from callpilot.dashboard.schemas import CallDetail, CallSummary

SSE_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


def build_dashboard_router(engine: Engine, hub: EventHub, require_user: Authenticator) -> APIRouter:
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
    async def stream_events() -> StreamingResponse:
        return StreamingResponse(hub.stream(), media_type="text/event-stream", headers=SSE_HEADERS)

    return router
