"""Urgent escalations are listed above the others; each group is sorted by longest wait first."""

import random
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
        urgent: bool = False,
        status: EscalationStatus = WAITING,
        waited: float = 0,
        stopped_after: float | None = None,
        waiting_since: datetime | None = None,
    ) -> None:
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
                    is_urgent=urgent,
                )
            )
            db.commit()

    def ids(self) -> list[str]:
        with Session(self.engine) as db:
            return [card.id for card in list_inbox(db, NOW)]


@pytest.fixture
def inbox(seeded_engine) -> Inbox:
    return Inbox(seeded_engine)


def test_an_urgent_escalation_comes_before_a_non_urgent_one_that_waited_longer(inbox):
    inbox.add("calm-long", waited=600)
    inbox.add("urgent-short", urgent=True, waited=5)

    assert inbox.ids() == ["urgent-short", "calm-long"]


def test_among_urgent_escalations_the_longest_wait_comes_first(inbox):
    inbox.add("urgent-short", urgent=True, waited=10)
    inbox.add("urgent-long", urgent=True, waited=300)
    inbox.add("urgent-middle", urgent=True, waited=60)

    assert inbox.ids() == ["urgent-long", "urgent-middle", "urgent-short"]


def test_among_non_urgent_escalations_the_longest_wait_comes_first(inbox):
    inbox.add("calm-short", waited=10)
    inbox.add("calm-long", waited=300)

    assert inbox.ids() == ["calm-long", "calm-short"]


def test_an_urgent_callback_comes_before_a_non_urgent_caller_who_is_still_waiting(inbox):
    inbox.add("calm-waiting", waited=900)
    inbox.add("urgent-callback", urgent=True, status=CALLBACK, waited=60, stopped_after=30)

    assert inbox.ids() == ["urgent-callback", "calm-waiting"]


def test_in_the_urgent_group_a_waiting_caller_comes_before_a_callback_that_waited_longer(inbox):
    inbox.add("urgent-callback", urgent=True, status=CALLBACK, waited=900, stopped_after=800)
    inbox.add("urgent-waiting", urgent=True, waited=5)

    assert inbox.ids() == ["urgent-waiting", "urgent-callback"]


def test_in_the_non_urgent_group_a_waiting_caller_comes_before_a_callback_that_waited_longer(inbox):
    inbox.add("calm-callback", status=CALLBACK, waited=900, stopped_after=800)
    inbox.add("calm-waiting", waited=5)

    assert inbox.ids() == ["calm-waiting", "calm-callback"]


def test_a_callback_is_ordered_by_its_frozen_wait_within_the_urgent_group(inbox):
    inbox.add("callback-short", urgent=True, status=CALLBACK, waited=900, stopped_after=20)
    inbox.add("callback-long", urgent=True, status=CALLBACK, waited=100, stopped_after=90)

    assert inbox.ids() == ["callback-long", "callback-short"]


def test_the_whole_order_with_every_combination_of_urgency_status_and_wait(inbox):
    inbox.add("calm-callback-long", status=CALLBACK, waited=800, stopped_after=700)
    inbox.add("calm-waiting-short", waited=20)
    inbox.add("urgent-callback-short", urgent=True, status=CALLBACK, waited=100, stopped_after=10)
    inbox.add("calm-waiting-long", waited=500)
    inbox.add("urgent-waiting-short", urgent=True, waited=30)
    inbox.add("urgent-callback-long", urgent=True, status=CALLBACK, waited=900, stopped_after=600)
    inbox.add("urgent-waiting-long", urgent=True, waited=400)
    inbox.add("calm-callback-short", status=CALLBACK, waited=300, stopped_after=15)

    assert inbox.ids() == [
        "urgent-waiting-long",
        "urgent-waiting-short",
        "urgent-callback-long",
        "urgent-callback-short",
        "calm-waiting-long",
        "calm-waiting-short",
        "calm-callback-long",
        "calm-callback-short",
    ]


def test_equal_waits_among_urgent_escalations_are_ordered_by_who_started_waiting_first(inbox):
    inbox.add("started-later", urgent=True, waiting_since=NOW - timedelta(seconds=100.2))
    inbox.add("started-earlier", urgent=True, waiting_since=NOW - timedelta(seconds=100.8))

    assert inbox.ids() == ["started-earlier", "started-later"]


def test_identical_urgent_waits_fall_back_to_the_escalation_id(inbox):
    for escalation_id in ("urgent-b", "urgent-c", "urgent-a"):
        inbox.add(escalation_id, urgent=True, waited=60)

    assert inbox.ids() == ["urgent-a", "urgent-b", "urgent-c"]


def test_the_order_does_not_depend_on_the_order_rows_were_inserted(inbox):
    rows = [
        ("u-wait", {"urgent": True, "waited": 50}),
        ("u-call", {"urgent": True, "status": CALLBACK, "waited": 500, "stopped_after": 400}),
        ("c-wait", {"waited": 900}),
        ("c-call", {"status": CALLBACK, "waited": 700, "stopped_after": 600}),
    ]
    expected = ["u-wait", "u-call", "c-wait", "c-call"]
    for seed in range(4):
        shuffled = rows[:]
        random.Random(seed).shuffle(shuffled)
        for escalation_id, options in shuffled:
            inbox.add(f"{seed}-{escalation_id}", **options)
        ids = [i for i in inbox.ids() if i.startswith(f"{seed}-")]
        assert [i.split("-", 1)[1] for i in ids] == expected


def test_urgent_escalations_that_are_taken_over_or_resolved_are_not_listed(inbox):
    inbox.add("taken", urgent=True, status=EscalationStatus.TAKEN_OVER)
    inbox.add("done", urgent=True, status=EscalationStatus.RESOLVED)
    inbox.add("waiting", urgent=True)

    assert inbox.ids() == ["waiting"]


def test_the_inbox_over_http_lists_urgent_first_and_carries_the_urgent_flag_and_intent(demo_app):
    demo_app.sign_in()
    now = demo_app.clock()
    for escalation_id, urgent, waited in (("calm", False, 900), ("urgent", True, 10)):
        with Session(demo_app.engine) as db:
            db.add(
                Escalation(
                    id=escalation_id,
                    call_id=f"call-{escalation_id}",
                    customer_id="cust-diya",
                    reason=EscalationReason.VERIFICATION_FAILED,
                    tier="T1",
                    waiting_since=now - timedelta(seconds=waited),
                    reason_text="reason",
                    ai_summary="summary",
                    suggested_next_step="next",
                    is_urgent=urgent,
                    card_block_intent="lost" if urgent else None,
                )
            )
            db.commit()

    cards = demo_app.client.get("/api/escalations").json()

    assert [(c["id"], c["isUrgent"], c["cardBlockIntent"]) for c in cards] == [
        ("urgent", True, "lost"),
        ("calm", False, None),
    ]
