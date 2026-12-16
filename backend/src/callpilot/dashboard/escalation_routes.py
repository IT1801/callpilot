from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import Authenticator
from callpilot.clock import Clock
from callpilot.dashboard import escalation_queries
from callpilot.dashboard.schemas import EscalationCard, EscalationDetail


def build_escalation_router(engine: Engine, clock: Clock, require_user: Authenticator) -> APIRouter:
    router = APIRouter(
        prefix="/api/escalations", tags=["escalations"], dependencies=[Depends(require_user)]
    )

    @router.get("", response_model=list[EscalationCard])
    def list_inbox() -> list[EscalationCard]:
        with Session(engine) as db:
            return escalation_queries.list_inbox(db, clock())

    @router.get("/{escalation_id}", response_model=EscalationDetail)
    def get_escalation(escalation_id: str) -> EscalationDetail:
        with Session(engine) as db:
            detail = escalation_queries.find_escalation_detail(db, escalation_id, clock())
        if detail is None:
            raise HTTPException(status_code=404, detail="Escalation not found.")
        return detail

    return router
