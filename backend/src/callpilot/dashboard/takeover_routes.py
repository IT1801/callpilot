from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import Authenticator
from callpilot.access.users import User
from callpilot.clock import Clock
from callpilot.conversation.takeover_flow import UNDO_WINDOW
from callpilot.dashboard import escalation_queries
from callpilot.dashboard.schemas import (
    EscalationDetail,
    EscalationOut,
    TakeoverRefusal,
    TakeoverStartedOut,
)
from callpilot.dashboard.takeover_desk import Refused, TakeoverDesk, TakeoverStarted
from callpilot.escalation.takeover import EscalationNotFound, Supervisor

REFUSAL_RESPONSE = {409: {"model": TakeoverRefusal}}
UNDO_SECONDS = int(UNDO_WINDOW.total_seconds())


def build_takeover_router(
    desk: TakeoverDesk, engine: Engine, clock: Clock, require_user: Authenticator
) -> APIRouter:
    router = APIRouter(
        prefix="/api/escalations", tags=["takeover"], dependencies=[Depends(require_user)]
    )

    def read_detail(escalation_id: str) -> EscalationDetail:
        with Session(engine) as db:
            return escalation_queries.find_escalation_detail(db, escalation_id, clock())

    @router.post(
        "/{escalation_id}/accept", response_model=TakeoverStartedOut, responses=REFUSAL_RESPONSE
    )
    async def accept(escalation_id: str, user: Annotated[User, Depends(require_user)]):
        outcome = await desk.accept(escalation_id, Supervisor(user.id, user.name))
        if isinstance(outcome, TakeoverStarted):
            return TakeoverStartedOut(
                escalation=read_detail(escalation_id),
                audio_ticket=outcome.audio_ticket,
                undo_seconds=UNDO_SECONDS,
                recording_reminder=outcome.recording_reminder,
            )
        return _failure_response(outcome)

    @router.post("/{escalation_id}/undo", response_model=EscalationOut, responses=REFUSAL_RESPONSE)
    async def undo(escalation_id: str, user: Annotated[User, Depends(require_user)]):
        outcome = await desk.undo(escalation_id, user.id)
        return _failure_response(outcome) or EscalationOut(escalation=read_detail(escalation_id))

    @router.post(
        "/{escalation_id}/end-call", response_model=EscalationOut, responses=REFUSAL_RESPONSE
    )
    async def end_call(escalation_id: str, user: Annotated[User, Depends(require_user)]):
        outcome = await desk.end_call(escalation_id, user.id)
        return _failure_response(outcome) or EscalationOut(escalation=read_detail(escalation_id))

    return router


def _failure_response(outcome: object) -> JSONResponse | None:
    if isinstance(outcome, EscalationNotFound):
        raise HTTPException(status_code=404, detail="Escalation not found.")
    if isinstance(outcome, Refused):
        body = TakeoverRefusal(
            code=outcome.code, message=outcome.message, taken_over_by=outcome.taken_over_by
        )
        return JSONResponse(status_code=409, content=body.model_dump(by_alias=True, mode="json"))
    return None
