"""After a restart, unfinished attempts fail (and still count) and running campaigns are stopped."""

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.collections import attempts, campaigns
from callpilot.collections.models import CallAttempt, Campaign, CampaignBorrower, CampaignStatus
from callpilot.collections.recovery import recover_after_restart
from callpilot.conversation.outbound import AttemptOutcome
from tests.card_support import audit_events
from tests.collections_support import AARAV_ROW, TODAY_AT_TEN_UTC, borrower_file
from tests.support import FakeClock


class Bench:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock(TODAY_AT_TEN_UTC)
        self.audit = AuditTrail(engine, self.clock)
        self.campaign = campaigns.create_campaign(
            engine, self.clock, "Recovery", "b.csv", borrower_file(AARAV_ROW)
        )
        with Session(engine) as db:
            self.borrower = db.exec(select(CampaignBorrower)).one()

    def start_attempt(self) -> int:
        return attempts.start_attempt(self.engine, self.audit, self.clock, self.borrower)

    def set_status(self, status: CampaignStatus) -> None:
        with Session(self.engine) as db:
            campaign = db.get(Campaign, self.campaign.id)
            campaign.status = status
            db.add(campaign)
            db.commit()

    def status(self) -> CampaignStatus:
        with Session(self.engine) as db:
            return db.get(Campaign, self.campaign.id).status

    def attempt(self, attempt_id: int) -> CallAttempt:
        with Session(self.engine) as db:
            return db.get(CallAttempt, attempt_id)

    def recover(self) -> None:
        recover_after_restart(self.engine, self.audit, self.clock)


def test_a_pending_attempt_becomes_failed_and_is_settled(seeded_engine):
    bench = Bench(seeded_engine)
    attempt_id = bench.start_attempt()

    bench.recover()

    attempt = bench.attempt(attempt_id)
    assert attempt.outcome is AttemptOutcome.FAILED
    assert attempt.settled_at is not None


def test_a_recovered_attempt_still_exists_so_it_still_counts_toward_the_cap(seeded_engine):
    bench = Bench(seeded_engine)
    bench.start_attempt()

    bench.recover()

    with Session(seeded_engine) as db:
        assert len(db.exec(select(CallAttempt)).all()) == 1


def test_a_recovered_attempt_is_audited_as_failed_without_loan_data(seeded_engine):
    bench = Bench(seeded_engine)
    bench.start_attempt()

    bench.recover()

    [event] = audit_events(seeded_engine, "call_attempt.outcome")
    assert event.details == {
        "campaign_id": bench.campaign.id,
        "customer_id": "cust-aarav",
        "outcome": "failed",
    }


def test_an_attempt_that_already_has_an_outcome_is_left_alone(seeded_engine):
    bench = Bench(seeded_engine)
    attempt_id = bench.start_attempt()
    attempts.settle_attempt(
        seeded_engine, bench.audit, bench.clock, attempt_id, AttemptOutcome.NO_ANSWER
    )

    bench.recover()

    assert bench.attempt(attempt_id).outcome is AttemptOutcome.NO_ANSWER
    assert len(audit_events(seeded_engine, "call_attempt.outcome")) == 1


def test_a_running_campaign_becomes_stopped(seeded_engine):
    bench = Bench(seeded_engine)
    bench.set_status(CampaignStatus.RUNNING)

    bench.recover()

    assert bench.status() is CampaignStatus.STOPPED


@pytest.mark.parametrize(
    "status", [CampaignStatus.READY, CampaignStatus.FINISHED, CampaignStatus.STOPPED]
)
def test_campaigns_that_were_not_running_keep_their_status(seeded_engine, status):
    bench = Bench(seeded_engine)
    bench.set_status(status)

    bench.recover()

    assert bench.status() is status


def test_recovering_twice_changes_nothing_more(seeded_engine):
    bench = Bench(seeded_engine)
    bench.start_attempt()
    bench.set_status(CampaignStatus.RUNNING)
    bench.recover()

    bench.recover()

    assert len(audit_events(seeded_engine, "call_attempt.outcome")) == 1
    assert bench.status() is CampaignStatus.STOPPED
