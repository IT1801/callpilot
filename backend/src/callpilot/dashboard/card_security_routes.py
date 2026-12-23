from fastapi import APIRouter, Depends
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import Authenticator
from callpilot.dashboard import card_security_queries
from callpilot.dashboard.schemas import CardBlockRow, FailedAttemptRow


def build_card_security_router(engine: Engine, require_user: Authenticator) -> APIRouter:
    router = APIRouter(
        prefix="/api/card-security", tags=["card-security"], dependencies=[Depends(require_user)]
    )

    @router.get("/blocks", response_model=list[CardBlockRow])
    def list_card_blocks() -> list[CardBlockRow]:
        with Session(engine) as db:
            return card_security_queries.list_card_blocks(db)

    @router.get("/failed-verifications", response_model=list[FailedAttemptRow])
    def list_failed_verifications() -> list[FailedAttemptRow]:
        with Session(engine) as db:
            return card_security_queries.list_failed_verifications(db)

    return router
