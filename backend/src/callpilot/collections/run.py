import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from loguru import logger
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.banking import accounts
from callpilot.clock import Clock, as_utc
from callpilot.collections import attempts, campaigns
from callpilot.collections.call_link import CampaignCallLink, CampaignPublisher
from callpilot.collections.contact_rules import Dial, Skip, eligibility
from callpilot.collections.models import CampaignBorrower, ContactHold
from callpilot.conversation.outbound import AttemptOutcome, OutboundCall
from callpilot.conversation.recorder import OpenCall
from callpilot.telephony.ringer import Ring, RingOutcome, SoftphoneRinger

OutboundCallOpener = Callable[[str, OutboundCall], OpenCall]


@dataclass(frozen=True)
class Started:
    pass


@dataclass(frozen=True)
class RunInProgress:
    pass


@dataclass(frozen=True)
class CampaignFinished:
    pass


@dataclass(frozen=True)
class CampaignNotFound:
    pass


@dataclass(frozen=True)
class Stopping:
    pass


@dataclass(frozen=True)
class NotRunning:
    pass


StartResult = Started | RunInProgress | CampaignFinished | CampaignNotFound

RING_OUTCOMES_WITHOUT_A_CALL = (
    RingOutcome.NO_SOFTPHONE,
    RingOutcome.DECLINED,
    RingOutcome.TIMED_OUT,
    RingOutcome.CANCELLED,
)


class RunEngine:
    """Places a campaign's calls one at a time, in file order, as one background task."""

    def __init__(
        self,
        engine: Engine,
        clock: Clock,
        audit: AuditTrail,
        publish: CampaignPublisher,
        ringer: SoftphoneRinger,
        open_outbound_call: OutboundCallOpener,
        ring_timeout_seconds: float,
    ):
        self._engine = engine
        self._clock = clock
        self._audit = audit
        self._publish = publish
        self._ringer = ringer
        self._open_outbound_call = open_outbound_call
        self._ring_timeout_seconds = ring_timeout_seconds
        self._task: asyncio.Task | None = None
        self._running_campaign_id: str | None = None
        self._is_stop_requested = False
        self._unanswered_ring: Ring | None = None

    def start(self, campaign_id: str) -> StartResult:
        """Runs without awaiting, so two simultaneous starts cannot both pass the check."""
        if self._task is not None and not self._task.done():
            return RunInProgress()
        claim = campaigns.claim_run(self._engine, campaign_id)
        if claim is campaigns.RunClaim.NOT_FOUND:
            return CampaignNotFound()
        if claim is campaigns.RunClaim.FINISHED:
            return CampaignFinished()
        if claim is campaigns.RunClaim.BLOCKED:
            return RunInProgress()
        self._running_campaign_id = campaign_id
        self._is_stop_requested = False
        self._task = asyncio.create_task(self._run(campaign_id))
        return Started()

    def stop(self, campaign_id: str) -> Stopping | NotRunning:
        """No more dials. An answered call finishes; a ring nobody answered is cancelled."""
        is_running = self._task is not None and not self._task.done()
        if not is_running or self._running_campaign_id != campaign_id:
            return NotRunning()
        self._is_stop_requested = True
        if self._unanswered_ring is not None:
            self._unanswered_ring.cancel()
        return Stopping()

    async def shutdown(self) -> None:
        if self._task is None or self._task.done():
            return
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

    async def _run(self, campaign_id: str) -> None:
        was_interrupted = True
        try:
            for borrower_id in campaigns.borrower_ids_in_file_order(self._engine, campaign_id):
                if self._is_stop_requested:
                    break
                await self._visit(borrower_id)
            was_interrupted = self._is_stop_requested
        finally:
            campaigns.close_run(self._engine, campaign_id, was_interrupted)
            self._publish({"type": "campaign.updated", "campaignId": campaign_id})

    async def _visit(self, borrower_id: int) -> None:
        with Session(self._engine) as db:
            borrower = db.get(CampaignBorrower, borrower_id)
            hold = db.get(ContactHold, borrower.customer_id)
        attempt_times = attempts.dial_times_for_customer(self._engine, borrower.customer_id)
        decision = eligibility(borrower, hold, as_utc(self._clock()), attempt_times)
        if isinstance(decision, Skip):
            self._note_skip(borrower, decision)
        elif isinstance(decision, Dial):
            await self._dial(borrower)

    def _note_skip(self, borrower: CampaignBorrower, skip: Skip) -> None:
        campaigns.save_skip_reason(self._engine, borrower.id, skip.reason)
        self._publish({"type": "campaign.updated", "campaignId": borrower.campaign_id})

    async def _dial(self, borrower: CampaignBorrower) -> None:
        attempt_id = attempts.start_attempt(self._engine, self._audit, self._clock, borrower)
        self._publish({"type": "campaign.updated", "campaignId": borrower.campaign_id})
        try:
            await self._ring_and_wait(borrower, attempt_id)
        except Exception as error:  # noqa: BLE001 - one bad call must not end the whole run
            logger.error(f"campaign call attempt failed: {type(error).__name__}")
        self._fail_if_still_pending(attempt_id)
        self._publish({"type": "campaign.updated", "campaignId": borrower.campaign_id})

    async def _ring_and_wait(self, borrower: CampaignBorrower, attempt_id: int) -> None:
        ring = self._ringer.ring(
            borrower.customer_id, self._build_call_opener(borrower, attempt_id)
        )
        self._unanswered_ring = ring
        try:
            outcome = await ring.wait_for_answer(self._ring_timeout_seconds)
        finally:
            self._unanswered_ring = None
        if outcome in RING_OUTCOMES_WITHOUT_A_CALL:
            attempts.settle_attempt(
                self._engine, self._audit, self._clock, attempt_id, AttemptOutcome.NO_ANSWER
            )
        else:
            await ring.call_finished()

    def _build_call_opener(
        self, borrower: CampaignBorrower, attempt_id: int
    ) -> Callable[[], OpenCall]:
        with Session(self._engine) as db:
            first_name = accounts.find_customer(db, borrower.customer_id).name.split()[0]
        link = CampaignCallLink(
            self._engine,
            self._audit,
            self._clock,
            self._publish,
            attempt_id,
            borrower.id,
            borrower.campaign_id,
        )
        return lambda: self._open_outbound_call(
            borrower.customer_id, OutboundCall(first_name, link)
        )

    def _fail_if_still_pending(self, attempt_id: int) -> None:
        attempts.settle_attempt(
            self._engine, self._audit, self._clock, attempt_id, AttemptOutcome.FAILED
        )
