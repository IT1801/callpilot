"""The inbox lists people still waiting for a supervisor first, then callbacks, longest wait first."""

from datetime import datetime, timedelta

import pytest
from sqlmodel import Session

from callpilot.dashboard.escalation_queries import list_inbox
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus
from tests.support import START_OF_DAY_UTC

NOW = START_OF_DAY_UTC + timedelta(hours=1)
WAITING = EscalationStatus.WAITING
CALLBACK = EscalationStatus.CALLBACK_NEEDED


class Inbox:
    def __init__(self, engine):
        self.engine = engine
        self._count = 0

    def add(
        self,
        escalation_id: str,
        status: EscalationStatus = WAITING,
        waited: float = 0,
        stopped_after: float | None = None,
        waiting_since: datetime | None = None,
    ) -> None:
        """A waiting caller who has waited `waited` seconds at NOW; for a callback, the wait stopped
        `stopped_after` seconds after it started."""
        started = waiting_since or NOW - timedelta(seconds=waited)
        stopped = None if stopped_after is None else started + timedelta(seconds=stopped_after)
        self._count += 1
        with Session(self.engine) as db:
            db.add(
                Escalation(
                    id=escalation_id,
                    call_id=f"call-{self._count}",
                    customer_id="cust-aarav",
                    reason=EscalationReason.HUMAN_REQUESTED,
                    status=status,
                    tier="T0",
                    waiting_since=started,
                    wait_stopped_at=stopped,
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                )
            )
            db.commit()

    def ids(self) -> list[str]:
        with Session(self.engine) as db:
            return [card.id for card in list_inbox(db, NOW)]

    def cards(self):
        with Session(self.engine) as db:
            return list_inbox(db, NOW)


@pytest.fixture
def inbox(seeded_engine) -> Inbox:
    return Inbox(seeded_engine)


def test_waiting_callers_come_before_callbacks_even_when_the_callback_waited_longer(inbox):
    inbox.add("callback-long", CALLBACK, waited=900, stopped_after=800)
    inbox.add("waiting-short", WAITING, waited=5)

    assert inbox.ids() == ["waiting-short", "callback-long"]


def test_every_waiting_caller_precedes_every_callback(inbox):
    inbox.add("cb-1", CALLBACK, waited=500, stopped_after=400)
    inbox.add("w-1", WAITING, waited=10)
    inbox.add("cb-2", CALLBACK, waited=50, stopped_after=40)
    inbox.add("w-2", WAITING, waited=20)

    assert inbox.ids() == ["w-2", "w-1", "cb-1", "cb-2"]


def test_among_waiting_callers_the_longest_wait_comes_first(inbox):
    inbox.add("short", waited=30)
    inbox.add("longest", waited=500)
    inbox.add("middle", waited=120)

    assert inbox.ids() == ["longest", "middle", "short"]


def test_among_callbacks_the_longest_frozen_wait_comes_first(inbox):
    inbox.add("cb-short", CALLBACK, waited=300, stopped_after=20)
    inbox.add("cb-long", CALLBACK, waited=300, stopped_after=200)
    inbox.add("cb-middle", CALLBACK, waited=300, stopped_after=90)

    assert inbox.ids() == ["cb-long", "cb-middle", "cb-short"]


def test_a_callback_is_ordered_by_how_long_it_waited_not_by_when_it_started(inbox):
    inbox.add("started-early-gave-up-fast", CALLBACK, waited=1000, stopped_after=10)
    inbox.add("started-late-waited-long", CALLBACK, waited=100, stopped_after=100)

    assert inbox.ids() == ["started-late-waited-long", "started-early-gave-up-fast"]


def test_equal_waits_are_ordered_by_who_started_waiting_first(inbox):
    # Both have waited 10 whole seconds, but one started 0.8 seconds earlier.
    # Ids are chosen so that the id order is the opposite of the expected order.
    inbox.add("a-started-later", waiting_since=NOW - timedelta(seconds=10.1))
    inbox.add("z-started-earlier", waiting_since=NOW - timedelta(seconds=10.9))

    assert inbox.ids() == ["z-started-earlier", "a-started-later"]


def test_equal_waits_among_callbacks_are_ordered_by_who_started_waiting_first(inbox):
    inbox.add("a-started-later", CALLBACK, waited=100, stopped_after=30.1)
    inbox.add("z-started-earlier", CALLBACK, waited=101, stopped_after=30.9)

    assert inbox.ids() == ["z-started-earlier", "a-started-later"]


def test_identical_waits_fall_back_to_the_escalation_id(inbox):
    for escalation_id in ("b", "c", "a"):
        inbox.add(escalation_id, waited=60)

    assert inbox.ids() == ["a", "b", "c"]


def test_identical_callbacks_fall_back_to_the_escalation_id(inbox):
    for escalation_id in ("b", "c", "a"):
        inbox.add(escalation_id, CALLBACK, waited=60, stopped_after=60)

    assert inbox.ids() == ["a", "b", "c"]


def test_the_order_does_not_depend_on_the_order_rows_were_inserted(inbox):
    inbox.add("callback", CALLBACK, waited=60, stopped_after=60)
    inbox.add("waiting-b", waited=60)
    inbox.add("waiting-a", waited=60)

    assert inbox.ids() == ["waiting-a", "waiting-b", "callback"]


def test_escalations_that_are_taken_over_or_resolved_are_not_listed(inbox):
    inbox.add("waiting", waited=10)
    inbox.add("taken", EscalationStatus.TAKEN_OVER, waited=900)
    inbox.add("done", EscalationStatus.RESOLVED, waited=900)

    assert inbox.ids() == ["waiting"]
