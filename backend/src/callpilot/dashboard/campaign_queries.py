from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, col, select

from callpilot.banking.models import Customer
from callpilot.clock import as_utc, to_ist_iso
from callpilot.collections.contact_rules import SKIP_LABELS, WEEKLY_WINDOW, Skip, eligibility
from callpilot.collections.models import (
    CallAttempt,
    Campaign,
    CampaignBorrower,
    ContactHold,
    PromiseToPay,
)
from callpilot.dashboard.schemas import (
    BorrowerRowOut,
    CampaignDetailOut,
    CampaignOut,
    OutcomeCountsOut,
    PromiseOut,
)


def to_campaign_out(campaign: Campaign) -> CampaignOut:
    return CampaignOut(
        id=campaign.id,
        name=campaign.name,
        created_at_ist=to_ist_iso(campaign.created_at),
        status=campaign.status,
        borrower_count=campaign.borrower_count,
    )


def list_campaigns(db: Session) -> list[CampaignOut]:
    statement = select(Campaign).order_by(col(Campaign.created_at).desc())
    return [to_campaign_out(campaign) for campaign in db.exec(statement)]


def find_campaign_detail(db: Session, campaign_id: str, now: datetime) -> CampaignDetailOut | None:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        return None
    attempts = list(
        db.exec(
            select(CallAttempt)
            .where(CallAttempt.campaign_id == campaign_id)
            .order_by(CallAttempt.id)
        )
    )
    latest_by_borrower = {attempt.campaign_borrower_id: attempt for attempt in attempts}
    promises = {
        promise.campaign_borrower_id: promise
        for promise in db.exec(select(PromiseToPay).where(PromiseToPay.campaign_id == campaign_id))
    }
    statement = (
        select(CampaignBorrower, Customer)
        .join(Customer, CampaignBorrower.customer_id == Customer.id)
        .where(CampaignBorrower.campaign_id == campaign_id)
        .order_by(CampaignBorrower.row)
    )
    pairs = list(db.exec(statement))
    times_by_customer = _dial_times_by_customer(db, [borrower.customer_id for borrower, _ in pairs])
    rows = [
        _borrower_row(
            borrower,
            customer,
            latest_by_borrower,
            promises,
            _Standing(db.get(ContactHold, borrower.customer_id), times_by_customer[customer.id]),
            now,
        )
        for borrower, customer in pairs
    ]
    return CampaignDetailOut(
        campaign=to_campaign_out(campaign),
        attempted=len(latest_by_borrower),
        total=campaign.borrower_count,
        calls_made=len(attempts),
        outcome_counts=_count_outcomes(attempts),
        borrowers=rows,
    )


def _count_outcomes(attempts: list[CallAttempt]) -> OutcomeCountsOut:
    counts = OutcomeCountsOut()
    for attempt in attempts:
        if attempt.outcome is not None:
            setattr(counts, attempt.outcome.value, getattr(counts, attempt.outcome.value) + 1)
    return counts


@dataclass(frozen=True)
class _Standing:
    hold: ContactHold | None
    dial_times: list[datetime]


def _dial_times_by_customer(db: Session, customer_ids: list[str]) -> dict[str, list[datetime]]:
    times: dict[str, list[datetime]] = defaultdict(list)
    statement = select(CallAttempt.customer_id, CallAttempt.dialled_at).where(
        col(CallAttempt.customer_id).in_(customer_ids)
    )
    for customer_id, dialled_at in db.exec(statement):
        times[customer_id].append(dialled_at)
    return times


def _borrower_row(
    borrower: CampaignBorrower,
    customer: Customer,
    latest_by_borrower: dict[int, CallAttempt],
    promises: dict[int, PromiseToPay],
    standing: _Standing,
    now: datetime,
) -> BorrowerRowOut:
    attempt = latest_by_borrower.get(borrower.id)
    live_skip = _live_skip(borrower, standing, now)
    promise = promises.get(borrower.id)
    return BorrowerRowOut(
        row=borrower.row,
        name=customer.name,
        loan_id=borrower.loan_id,
        overdue_amount_paise=borrower.overdue_paise,
        is_being_called=attempt is not None and attempt.outcome is None,
        attempts_last_7_days=_attempts_in_last_7_days(standing.dial_times, now),
        last_outcome=attempt.outcome.value if attempt and attempt.outcome else None,
        last_detail=attempt.detail.value if attempt and attempt.detail else None,
        last_call_id=attempt.call_id if attempt else None,
        promise=PromiseOut(
            amount_rupees=promise.amount_rupees,
            promised_for=promise.promised_for,
            is_partial=promise.is_partial,
        )
        if promise
        else None,
        next_eligible_ist=live_skip.next_eligible_ist if live_skip else None,
        skip_reason=live_skip.label if live_skip else None,
    )


def _attempts_in_last_7_days(dial_times: list[datetime], now: datetime) -> int:
    return sum(1 for moment in dial_times if as_utc(moment) > as_utc(now) - WEEKLY_WINDOW)


@dataclass(frozen=True)
class _LiveSkip:
    label: str
    next_eligible_ist: str | None


def _live_skip(borrower: CampaignBorrower, standing: _Standing, now: datetime) -> _LiveSkip | None:
    """Only a borrower a run has skipped shows one; its label and time come from the same live decision."""
    if borrower.last_skip_reason is None:
        return None
    decision = eligibility(borrower, standing.hold, now, standing.dial_times)
    if not isinstance(decision, Skip):
        return None
    when = decision.next_eligible_at
    return _LiveSkip(SKIP_LABELS[decision.reason], to_ist_iso(when) if when else None)
