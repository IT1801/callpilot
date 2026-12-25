from datetime import datetime

from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.clock import Clock, as_utc, ist_date
from callpilot.collections.models import CampaignBorrower, FinalState, PromiseToPay
from callpilot.collections.promise_rules import check_promise
from callpilot.conversation.promise import PromiseDraft, PromiseOk


def record_promise(
    engine: Engine,
    audit: AuditTrail,
    clock: Clock,
    borrower_id: int,
    call_id: str,
    draft: PromiseDraft,
) -> bool:
    """One transaction: rule check, promise row and the borrower's final state. False if refused."""
    with Session(engine) as db:
        borrower = db.get(CampaignBorrower, borrower_id)
        rule = check_promise(
            draft.amount_rupees, draft.promised_for, borrower.overdue_paise, ist_date(clock())
        )
        if not isinstance(rule, PromiseOk):
            return False
        db.add(_promise_row(borrower, call_id, draft, as_utc(clock())))
        borrower.final_state = FinalState.PROMISE_TO_PAY
        db.add(borrower)
        try:
            db.commit()
        except IntegrityError:
            return False
        campaign_id, loan_id = borrower.campaign_id, borrower.loan_id
    audit.record(
        "promise.recorded",
        call_id,
        campaign_id=campaign_id,
        loan_id=loan_id,
        amount_rupees=str(draft.amount_rupees),
        promised_for=draft.promised_for.isoformat(),
    )
    return True


def _promise_row(
    borrower: CampaignBorrower, call_id: str, draft: PromiseDraft, recorded_at: datetime
) -> PromiseToPay:
    return PromiseToPay(
        call_id=call_id,
        campaign_id=borrower.campaign_id,
        campaign_borrower_id=borrower.id,
        loan_id=borrower.loan_id,
        amount_rupees=draft.amount_rupees,
        promised_for=draft.promised_for,
        is_partial=draft.is_partial,
        recorded_at=recorded_at,
    )
