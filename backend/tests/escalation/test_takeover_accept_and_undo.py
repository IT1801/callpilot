"""The escalation's own moves: waiting to taken over, back to waiting, and on to resolved."""

import threading
from datetime import UTC, datetime

import pytest
from sqlmodel import Session

from callpilot.audit.trail import AuditTrail
from callpilot.escalation.models import (
    Escalation,
    EscalationReason,
    EscalationStatus,
    TakeoverEnd,
)
from callpilot.escalation.takeover import (
    Accepted,
    AlreadyTaken,
    EscalationNotFound,
    NotAcceptable,
    Supervisor,
    TakeoverService,
)
from tests.support import FakeClock

PRIYA = Supervisor(1, "Priya Nair")
MEERA = Supervisor(2, "Meera Iyer")
CALL_ID = "call-1"
ESCALATION_ID = "esc-1"


class Bench:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        self.audit = AuditTrail(engine, self.clock)
        self.published: list[dict] = []
        self.service = TakeoverService(engine, self.audit, self.published.append)

    def add_escalation(
        self,
        status: EscalationStatus = EscalationStatus.WAITING,
        reason: EscalationReason = EscalationReason.HUMAN_REQUESTED,
    ) -> str:
        with Session(self.engine) as db:
            db.add(
                Escalation(
                    id=ESCALATION_ID,
                    call_id=CALL_ID,
                    customer_id="cust-aarav",
                    reason=reason,
                    status=status,
                    tier="T0",
                    waiting_since=datetime(2026, 3, 2, 10, 0, tzinfo=UTC),
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                )
            )
            db.commit()
        return ESCALATION_ID

    def row(self) -> Escalation:
        with Session(self.engine) as db:
            return db.get(Escalation, ESCALATION_ID)

    def audit_events(self, kind: str):
        return [e for e in self.audit.events_for_call(CALL_ID) if e.kind == kind]


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


# --- accept: the first supervisor wins ---


def test_the_first_supervisor_to_accept_gets_the_call_and_its_reason(bench):
    escalation_id = bench.add_escalation(reason=EscalationReason.CONSENT_REFUSED)

    outcome = bench.service.accept(escalation_id, PRIYA)

    assert outcome == Accepted(CALL_ID, EscalationReason.CONSENT_REFUSED)
    row = bench.row()
    assert (row.status, row.taken_over_by_id, row.taken_over_by_name) == (
        EscalationStatus.TAKEN_OVER,
        1,
        "Priya Nair",
    )


def test_a_second_supervisor_is_told_who_already_has_the_call(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    outcome = bench.service.accept(escalation_id, MEERA)

    assert outcome == AlreadyTaken("Priya Nair")
    assert bench.row().taken_over_by_id == 1


def test_a_losing_accept_writes_no_audit_row_and_publishes_nothing(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)
    bench.published.clear()

    bench.service.accept(escalation_id, MEERA)

    assert len(bench.audit_events("takeover.started")) == 1
    assert bench.published == []


def test_when_many_supervisors_accept_at_once_exactly_one_wins(bench):
    escalation_id = bench.add_escalation()
    supervisors = [Supervisor(10 + n, f"Supervisor {n}") for n in range(8)]
    start_together = threading.Barrier(len(supervisors))
    outcomes: list = []

    def accept(supervisor: Supervisor) -> None:
        start_together.wait()
        outcomes.append(bench.service.accept(escalation_id, supervisor))

    threads = [threading.Thread(target=accept, args=(s,)) for s in supervisors]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    winners = [o for o in outcomes if isinstance(o, Accepted)]
    losers = [o for o in outcomes if isinstance(o, AlreadyTaken)]
    assert (len(winners), len(losers)) == (1, len(supervisors) - 1)
    assert {loser.by for loser in losers} == {bench.row().taken_over_by_name}
    assert len(bench.audit_events("takeover.started")) == 1


@pytest.mark.parametrize("status", [EscalationStatus.CALLBACK_NEEDED, EscalationStatus.RESOLVED])
def test_an_escalation_that_is_not_waiting_cannot_be_accepted(bench, status):
    escalation_id = bench.add_escalation(status)

    outcome = bench.service.accept(escalation_id, PRIYA)

    assert outcome == NotAcceptable(status)
    assert bench.row().status is status
    assert bench.row().taken_over_by_id is None


def test_accepting_an_unknown_escalation_reports_not_found(bench):
    assert bench.service.accept("nope", PRIYA) == EscalationNotFound()


# --- accept: audit and live updates ---


def test_accepting_writes_a_takeover_started_audit_row_in_ist(bench):
    escalation_id = bench.add_escalation()

    bench.service.accept(escalation_id, PRIYA)

    [row] = bench.audit_events("takeover.started")
    assert row.call_id == CALL_ID
    assert row.details == {
        "escalation_id": escalation_id,
        "supervisor_id": "1",
        "supervisor_name": "Priya Nair",
    }
    assert row.occurred_at_ist == "2026-03-02T15:30:00+05:30"


def test_accepting_publishes_an_update_naming_the_supervisor(bench):
    escalation_id = bench.add_escalation()

    bench.service.accept(escalation_id, PRIYA)

    assert bench.published == [
        {
            "type": "escalation.updated",
            "escalationId": escalation_id,
            "callId": CALL_ID,
            "status": "taken_over",
            "takenOverBy": "Priya Nair",
        }
    ]


# --- release (undo) ---


def test_releasing_returns_the_escalation_to_waiting_and_clears_the_supervisor(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    assert bench.service.release(escalation_id, PRIYA) is True

    row = bench.row()
    assert (row.status, row.taken_over_by_id, row.taken_over_by_name) == (
        EscalationStatus.WAITING,
        None,
        None,
    )


def test_releasing_is_refused_for_a_supervisor_who_did_not_take_it(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    assert bench.service.release(escalation_id, MEERA) is False

    assert bench.row().status is EscalationStatus.TAKEN_OVER
    assert bench.audit_events("takeover.undone") == []


def test_releasing_an_escalation_nobody_took_changes_nothing(bench):
    escalation_id = bench.add_escalation()

    assert bench.service.release(escalation_id, PRIYA) is False

    assert bench.row().status is EscalationStatus.WAITING


def test_a_released_escalation_can_be_accepted_by_another_supervisor(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)
    bench.service.release(escalation_id, PRIYA)

    outcome = bench.service.accept(escalation_id, MEERA)

    assert isinstance(outcome, Accepted)
    assert bench.row().taken_over_by_name == "Meera Iyer"


def test_releasing_writes_a_takeover_undone_audit_row(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    bench.service.release(escalation_id, PRIYA)

    [row] = bench.audit_events("takeover.undone")
    assert row.details == {
        "escalation_id": escalation_id,
        "supervisor_id": "1",
        "supervisor_name": "Priya Nair",
    }


def test_releasing_publishes_a_waiting_update_without_a_supervisor(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)
    bench.published.clear()

    bench.service.release(escalation_id, PRIYA)

    assert bench.published == [
        {
            "type": "escalation.updated",
            "escalationId": escalation_id,
            "callId": CALL_ID,
            "status": "waiting",
        }
    ]


# --- resolve (the call is over) ---


@pytest.mark.parametrize("cause", list(TakeoverEnd))
def test_resolving_marks_it_resolved_and_audits_the_cause(bench, cause):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    assert bench.service.resolve(escalation_id, cause) is True

    assert bench.row().status is EscalationStatus.RESOLVED
    [row] = bench.audit_events("takeover.ended")
    assert row.details == {
        "escalation_id": escalation_id,
        "supervisor_id": "1",
        "cause": cause.value,
    }


def test_resolving_keeps_the_name_of_the_supervisor_who_had_the_call(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)

    bench.service.resolve(escalation_id, TakeoverEnd.SUPERVISOR_ENDED)

    assert bench.row().taken_over_by_name == "Priya Nair"


def test_resolving_publishes_the_cause_and_the_supervisor(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)
    bench.published.clear()

    bench.service.resolve(escalation_id, TakeoverEnd.CALLER_DISCONNECTED)

    assert bench.published == [
        {
            "type": "escalation.updated",
            "escalationId": escalation_id,
            "callId": CALL_ID,
            "status": "resolved",
            "takenOverBy": "Priya Nair",
            "cause": "caller_disconnected",
        }
    ]


def test_an_escalation_nobody_took_cannot_be_resolved(bench):
    escalation_id = bench.add_escalation()

    assert bench.service.resolve(escalation_id, TakeoverEnd.SUPERVISOR_ENDED) is False

    assert bench.row().status is EscalationStatus.WAITING
    assert bench.audit_events("takeover.ended") == []


def test_resolving_twice_audits_the_end_once(bench):
    escalation_id = bench.add_escalation()
    bench.service.accept(escalation_id, PRIYA)
    bench.service.resolve(escalation_id, TakeoverEnd.SUPERVISOR_ENDED)

    assert bench.service.resolve(escalation_id, TakeoverEnd.CALLER_DISCONNECTED) is False

    assert len(bench.audit_events("takeover.ended")) == 1
