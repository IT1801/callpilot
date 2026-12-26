from collections.abc import Callable
from datetime import date

from sqlalchemy import Engine
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.verified_caller import VerifiedCallerRef, require_step_up
from callpilot.clock import Clock, ist_date
from callpilot.collections import attempts, campaigns, holds, outcomes, promises
from callpilot.collections.models import (
    Campaign,
    CampaignBorrower,
    FinalState,
    HoldReason,
    PromiseToPay,
)
from callpilot.collections.promise_rules import check_promise
from callpilot.conversation.outbound import (
    AttemptOutcome,
    ContactRequestKind,
    OutboundHandoverFacts,
    OutcomeDetail,
)
from callpilot.conversation.promise import OverdueFacts, PromiseCheck, PromiseDraft

CampaignPublisher = Callable[[dict], None]


class CampaignCallLink:
    """One call attempt's view of its campaign. Loan facts come out only for a T2 caller."""

    def __init__(
        self,
        engine: Engine,
        audit: AuditTrail,
        clock: Clock,
        publish: CampaignPublisher,
        attempt_id: int,
        borrower_id: int,
        campaign_id: str,
    ):
        self._engine = engine
        self._audit = audit
        self._clock = clock
        self._publish = publish
        self._attempt_id = attempt_id
        self._borrower_id = borrower_id
        self._campaign_id = campaign_id
        self._call_id: str | None = None
        self._noted: list[outcomes.NotedOutcome] = []

    @property
    def campaign_id(self) -> str:
        return self._campaign_id

    def call_opened(self, call_id: str) -> None:
        self._call_id = call_id
        attempts.link_call(self._engine, self._attempt_id, call_id)
        self._publish_update()

    def overdue_facts(self, caller: VerifiedCallerRef) -> OverdueFacts:
        borrower = self._borrower_for(caller)
        return OverdueFacts(borrower.overdue_paise, borrower.overdue_since)

    def check_promise(
        self, caller: VerifiedCallerRef, amount_rupees: int, promised_for: date
    ) -> PromiseCheck:
        borrower = self._borrower_for(caller)
        return check_promise(
            amount_rupees, promised_for, borrower.overdue_paise, ist_date(self._clock())
        )

    def record_promise(self, caller: VerifiedCallerRef, draft: PromiseDraft) -> bool:
        self._borrower_for(caller)
        recorded = promises.record_promise(
            self._engine, self._audit, self._clock, self._borrower_id, self._call_id, draft
        )
        if recorded:
            self.note_outcome(AttemptOutcome.PROMISE_TO_PAY, None)
            self._publish_update()
        return recorded

    def mark_wrong_number(self) -> None:
        campaigns.mark_final_state(self._engine, self._borrower_id, FinalState.WRONG_NUMBER)
        self.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.WRONG_NUMBER)
        self._publish_update()

    def place_hold(self, kind: ContactRequestKind, tier: str) -> None:
        with Session(self._engine) as db:
            customer_id = db.get(CampaignBorrower, self._borrower_id).customer_id
        holds.place_hold(
            self._engine, self._audit, self._clock, customer_id, HoldReason(kind.value),
            self._call_id, self._campaign_id, tier,
        )  # fmt: skip
        campaigns.mark_final_state(self._engine, self._borrower_id, FinalState.OPTED_OUT)
        self.note_outcome(AttemptOutcome.OPTED_OUT, None)
        self._publish_update()

    def note_outcome(self, outcome: AttemptOutcome, detail: OutcomeDetail | None) -> None:
        self._noted.append((outcome, detail))

    def handover_facts(self) -> OutboundHandoverFacts:
        with Session(self._engine) as db:
            borrower = db.get(CampaignBorrower, self._borrower_id)
            campaign = db.get(Campaign, self._campaign_id)
            promise = db.exec(
                select(PromiseToPay).where(PromiseToPay.call_id == self._call_id)
            ).first()
            return OutboundHandoverFacts(campaign.name, borrower.overdue_paise, _draft_of(promise))

    def call_ended(self) -> None:
        outcome, detail = outcomes.settle(self._noted)
        attempts.settle_attempt(
            self._engine, self._audit, self._clock, self._attempt_id, outcome, detail
        )
        self._publish_update()

    def _borrower_for(self, caller: VerifiedCallerRef) -> CampaignBorrower:
        require_step_up(caller)
        with Session(self._engine) as db:
            borrower = db.get(CampaignBorrower, self._borrower_id)
        if caller.customer_id != borrower.customer_id:
            raise PermissionError("The caller is not the borrower this call was placed to")
        return borrower

    def _publish_update(self) -> None:
        self._publish({"type": "campaign.updated", "campaignId": self._campaign_id})


def _draft_of(promise: PromiseToPay | None) -> PromiseDraft | None:
    if promise is None:
        return None
    return PromiseDraft(promise.amount_rupees, promise.promised_for, promise.is_partial)
