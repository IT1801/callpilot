import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Engine, exists, update
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, select

from callpilot.banking.loans import loan_directory
from callpilot.clock import Clock, as_utc, ist_date
from callpilot.collections.csv_upload import UploadCheck, UploadError, check_borrower_file
from callpilot.collections.models import Campaign, CampaignBorrower, CampaignStatus, FinalState

NAME_REQUIRED_MESSAGE = "Enter a campaign name"


class CampaignRefused(Exception):
    def __init__(self, errors: tuple[UploadError, ...], name_error: str | None):
        super().__init__("The campaign was refused.")
        self.errors = errors
        self.name_error = name_error


class RunClaim(StrEnum):
    CLAIMED = "claimed"
    NOT_FOUND = "not_found"
    FINISHED = "finished"
    BLOCKED = "blocked"


def preview_upload(engine: Engine, clock: Clock, file_name: str, raw: bytes) -> UploadCheck:
    with Session(engine) as db:
        return check_borrower_file(file_name, raw, loan_directory(db), ist_date(clock()))


def create_campaign(
    engine: Engine, clock: Clock, name: str, file_name: str, raw: bytes
) -> Campaign:
    """All or nothing: the file is checked again inside the transaction that stores it."""
    with Session(engine) as db:
        check = check_borrower_file(file_name, raw, loan_directory(db), ist_date(clock()))
        name_error = None if name.strip() else NAME_REQUIRED_MESSAGE
        if check.errors or name_error:
            raise CampaignRefused(check.errors, name_error)
        campaign = _new_campaign(name.strip(), file_name, as_utc(clock()), len(check.rows))
        db.add(campaign)
        db.flush()
        db.add_all(_borrowers_of(campaign.id, check))
        db.commit()
        db.refresh(campaign)
        return campaign


def claim_run(engine: Engine, campaign_id: str) -> RunClaim:
    """Marks the campaign running unless any campaign already is, in one conditional UPDATE."""
    running_elsewhere = aliased(Campaign)
    with Session(engine) as db:
        campaign = db.get(Campaign, campaign_id)
        if campaign is None:
            return RunClaim.NOT_FOUND
        if campaign.status is CampaignStatus.FINISHED:
            return RunClaim.FINISHED
        claimed = db.exec(
            update(Campaign)
            .where(
                Campaign.id == campaign_id,
                col(Campaign.status).in_((CampaignStatus.READY, CampaignStatus.STOPPED)),
                ~exists().where(running_elsewhere.status == CampaignStatus.RUNNING),
            )
            .values(status=CampaignStatus.RUNNING)
        ).rowcount
        db.commit()
    return RunClaim.CLAIMED if claimed else RunClaim.BLOCKED


def close_run(engine: Engine, campaign_id: str, was_interrupted: bool) -> CampaignStatus:
    with Session(engine) as db:
        campaign = db.get(Campaign, campaign_id)
        campaign.status = _status_after_run(db, campaign_id, was_interrupted)
        db.add(campaign)
        db.commit()
        return campaign.status


def mark_final_state(engine: Engine, borrower_id: int, final_state: FinalState) -> None:
    """Sets a borrower's final state in this campaign, unless it already has one."""
    with Session(engine) as db:
        db.exec(
            update(CampaignBorrower)
            .where(CampaignBorrower.id == borrower_id, col(CampaignBorrower.final_state).is_(None))
            .values(final_state=final_state)
        )
        db.commit()


def save_skip_reason(engine: Engine, borrower_id: int, reason: str) -> None:
    with Session(engine) as db:
        db.exec(
            update(CampaignBorrower)
            .where(CampaignBorrower.id == borrower_id)
            .values(last_skip_reason=reason)
        )
        db.commit()


def borrower_ids_in_file_order(engine: Engine, campaign_id: str) -> list[int]:
    statement = (
        select(CampaignBorrower.id)
        .where(CampaignBorrower.campaign_id == campaign_id)
        .order_by(CampaignBorrower.row)
    )
    with Session(engine) as db:
        return list(db.exec(statement))


def _status_after_run(db: Session, campaign_id: str, was_interrupted: bool) -> CampaignStatus:
    if was_interrupted:
        return CampaignStatus.STOPPED
    open_borrower = db.exec(
        select(CampaignBorrower.id).where(
            CampaignBorrower.campaign_id == campaign_id,
            col(CampaignBorrower.final_state).is_(None),
        )
    ).first()
    return CampaignStatus.READY if open_borrower is not None else CampaignStatus.FINISHED


def _new_campaign(name: str, file_name: str, created_at: datetime, borrower_count: int) -> Campaign:
    return Campaign(
        id=uuid.uuid4().hex[:12],
        name=name,
        file_name=file_name,
        created_at=created_at,
        borrower_count=borrower_count,
    )


def _borrowers_of(campaign_id: str, check: UploadCheck) -> list[CampaignBorrower]:
    return [
        CampaignBorrower(
            campaign_id=campaign_id,
            row=row.row,
            customer_id=row.customer_id,
            loan_id=row.loan_id,
            overdue_paise=row.overdue_paise,
            overdue_since=row.overdue_since,
            timezone=row.timezone,
        )
        for row in check.rows
    ]
