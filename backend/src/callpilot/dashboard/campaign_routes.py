from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.routes import Authenticator
from callpilot.clock import Clock, to_ist_iso
from callpilot.collections import campaigns
from callpilot.collections.csv_upload import MAX_FILE_BYTES, UploadError
from callpilot.collections.models import Campaign
from callpilot.collections.run import (
    CampaignFinished,
    CampaignNotFound,
    NotRunning,
    RunEngine,
    RunInProgress,
)
from callpilot.dashboard import campaign_queries
from callpilot.dashboard.schemas import (
    CampaignDetailOut,
    CampaignOut,
    CampaignRefusalOut,
    ClockOut,
    RunRefusal,
    RunRefusalCode,
    UploadErrorOut,
    UploadPreviewOut,
)

REFUSAL_RESPONSE = {409: {"model": RunRefusal}}
NOT_RUNNING_REFUSAL = RunRefusal(
    code=RunRefusalCode.NOT_RUNNING, message="This campaign is not running"
)
RUN_REFUSALS = {
    RunInProgress: RunRefusal(
        code=RunRefusalCode.RUN_IN_PROGRESS, message="Another campaign run is in progress"
    ),
    CampaignFinished: RunRefusal(
        code=RunRefusalCode.CAMPAIGN_FINISHED, message="Every borrower in this campaign is done"
    ),
}


def build_campaign_router(
    engine: Engine,
    clock: Clock,
    runs: RunEngine,
    require_user: Authenticator,
    is_clock_shifted: bool = False,
) -> APIRouter:
    router = APIRouter(
        prefix="/api/campaigns", tags=["campaigns"], dependencies=[Depends(require_user)]
    )

    @router.post("/preview", response_model=UploadPreviewOut, responses={413: {}})
    async def preview(file: UploadFile) -> UploadPreviewOut:
        raw = await _read_limited(file)
        check = campaigns.preview_upload(engine, clock, file.filename or "", raw)
        return UploadPreviewOut(
            file_name=check.file_name,
            row_count=check.row_count,
            errors=_error_list(check.errors),
        )

    @router.post(
        "",
        response_model=CampaignOut,
        status_code=201,
        responses={413: {}, 422: {"model": CampaignRefusalOut}},
    )
    async def create(file: UploadFile, name: Annotated[str, Form()] = ""):
        raw = await _read_limited(file)
        try:
            campaign = campaigns.create_campaign(engine, clock, name, file.filename or "", raw)
        except campaigns.CampaignRefused as refused:
            body = CampaignRefusalOut(
                errors=_error_list(refused.errors), name_error=refused.name_error
            )
            return JSONResponse(
                status_code=422, content=body.model_dump(by_alias=True, mode="json")
            )
        return campaign_queries.to_campaign_out(campaign)

    @router.get("", response_model=list[CampaignOut])
    def list_all() -> list[CampaignOut]:
        with Session(engine) as db:
            return campaign_queries.list_campaigns(db)

    @router.get("/clock", response_model=ClockOut)
    def demo_clock() -> ClockOut:
        return ClockOut(is_shifted=is_clock_shifted, now_ist=to_ist_iso(clock()))

    @router.get("/{campaign_id}", response_model=CampaignDetailOut)
    def detail(campaign_id: str) -> CampaignDetailOut:
        with Session(engine) as db:
            found = campaign_queries.find_campaign_detail(db, campaign_id, clock())
        if found is None:
            raise HTTPException(status_code=404, detail="Campaign not found.")
        return found

    @router.post("/{campaign_id}/run", status_code=202, responses=REFUSAL_RESPONSE)
    async def run(campaign_id: str):
        result = runs.start(campaign_id)
        if isinstance(result, CampaignNotFound):
            raise HTTPException(status_code=404, detail="Campaign not found.")
        refusal = RUN_REFUSALS.get(type(result))
        if refusal is None:
            return JSONResponse(status_code=202, content={})
        return _refusal_response(refusal)

    @router.post("/{campaign_id}/stop", status_code=202, responses=REFUSAL_RESPONSE)
    async def stop(campaign_id: str):
        with Session(engine) as db:
            if db.get(Campaign, campaign_id) is None:
                raise HTTPException(status_code=404, detail="Campaign not found.")
        if isinstance(runs.stop(campaign_id), NotRunning):
            return _refusal_response(NOT_RUNNING_REFUSAL)
        return JSONResponse(status_code=202, content={})

    return router


def _refusal_response(refusal: RunRefusal) -> JSONResponse:
    return JSONResponse(status_code=409, content=refusal.model_dump(by_alias=True, mode="json"))


async def _read_limited(file: UploadFile) -> bytes:
    raw = await file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 1 MB.")
    return raw


def _error_list(errors: tuple[UploadError, ...]) -> list[UploadErrorOut]:
    return [UploadErrorOut(row=error.row, message=error.message) for error in errors]
