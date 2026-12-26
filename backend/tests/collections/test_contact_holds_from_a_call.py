"""A dispute or stop request puts the borrower on a permanent hold, audited each time, and ends as Opted out."""

import inspect

import pytest
from sqlmodel import Session, select

from callpilot.collections import holds
from callpilot.collections.models import ContactHold, FinalState, HoldReason
from callpilot.conversation.outbound import AttemptOutcome, ContactRequestKind
from tests.card_support import audit_events
from tests.collections.test_campaign_call_link import Bench
from tests.collections_support import AARAV, LOAN_CAMPAIGN_NAME


@pytest.fixture
def bench(seeded_engine) -> Bench:
    bench = Bench(seeded_engine)
    bench.open_call()
    return bench


def hold_rows(bench: Bench) -> list[ContactHold]:
    with Session(bench.engine) as db:
        return list(db.exec(select(ContactHold)))


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (ContactRequestKind.DISPUTE, HoldReason.DISPUTE),
        (ContactRequestKind.STOP_CALLING, HoldReason.STOP_CALLING),
    ],
)
def test_a_request_places_a_hold_on_the_borrower_with_the_call_and_the_campaign(
    bench, kind, reason
):
    bench.link.place_hold(kind, "T1")

    [hold] = hold_rows(bench)
    assert (hold.customer_id, hold.reason, hold.call_id, hold.campaign_id) == (
        AARAV,
        reason,
        "call-1",
        bench.campaign_id,
    )


def test_a_request_makes_the_borrower_final_in_this_campaign_as_opted_out(bench):
    bench.link.place_hold(ContactRequestKind.STOP_CALLING, "T0")

    assert bench.final_state() is FinalState.OPTED_OUT


def test_ending_the_call_settles_the_attempt_as_opted_out_with_no_detail(bench):
    bench.link.place_hold(ContactRequestKind.DISPUTE, "T2")

    bench.link.call_ended()

    attempt = bench.attempt()
    assert attempt.outcome is AttemptOutcome.OPTED_OUT
    assert attempt.detail is None


def test_a_request_followed_by_a_handover_still_settles_as_opted_out(bench):
    bench.link.place_hold(ContactRequestKind.DISPUTE, "T2")
    bench.link.note_outcome(AttemptOutcome.CONNECTED, None)

    bench.link.call_ended()

    assert bench.attempt().outcome is AttemptOutcome.OPTED_OUT


def test_the_campaign_page_is_told_to_refresh_when_a_hold_is_placed(bench):
    bench.published.clear()

    bench.link.place_hold(ContactRequestKind.DISPUTE, "T1")

    assert {"type": "campaign.updated", "campaignId": bench.campaign_id} in bench.published


# --- audit ---


@pytest.mark.parametrize("tier", ["T0", "T1", "T2"])
def test_every_request_is_audited_with_borrower_campaign_type_tier_call_and_ist_time(bench, tier):
    bench.link.place_hold(ContactRequestKind.STOP_CALLING, tier)

    [event] = audit_events(bench.engine, "contact_hold.placed")

    assert event.call_id == "call-1"
    assert event.occurred_at_ist == "2026-12-30T15:30:00+05:30"
    assert event.details == {
        "customer_id": AARAV,
        "campaign_id": bench.campaign_id,
        "reason": "stop_calling",
        "tier": tier,
    }


def test_the_audit_event_carries_no_loan_detail_and_no_campaign_name(bench):
    bench.link.place_hold(ContactRequestKind.DISPUTE, "T1")

    [event] = audit_events(bench.engine, "contact_hold.placed")

    text = str(event.details) + str(event.call_id)
    for secret in ("36900", "36,900", "loan-cust-aarav", LOAN_CAMPAIGN_NAME):
        assert secret not in text


# --- the first request wins ---


def test_a_second_request_leaves_the_first_hold_type_and_is_audited_again(bench):
    bench.link.place_hold(ContactRequestKind.DISPUTE, "T1")
    bench.link.place_hold(ContactRequestKind.STOP_CALLING, "T2")

    [hold] = hold_rows(bench)
    events = audit_events(bench.engine, "contact_hold.placed")
    assert hold.reason is HoldReason.DISPUTE
    assert [(e.details["reason"], e.details["tier"]) for e in events] == [
        ("dispute", "T1"),
        ("stop_calling", "T2"),
    ]


def test_placing_a_hold_reports_whether_it_is_new(bench):
    first = holds.place_hold(
        bench.engine, bench.audit, bench.clock, AARAV, HoldReason.DISPUTE, "call-1",
        bench.campaign_id, "T1",
    )  # fmt: skip
    again = holds.place_hold(
        bench.engine, bench.audit, bench.clock, AARAV, HoldReason.STOP_CALLING, "call-1",
        bench.campaign_id, "T1",
    )  # fmt: skip

    assert (first, again) == (True, False)


def test_a_hold_in_one_campaign_is_the_borrowers_hold_in_every_campaign(bench):
    bench.link.place_hold(ContactRequestKind.DISPUTE, "T1")

    with Session(bench.engine) as db:
        hold = db.get(ContactHold, AARAV)

    assert hold is not None and hold.campaign_id == bench.campaign_id


# --- nothing lifts a hold ---


def test_the_holds_module_offers_only_a_way_to_place_one():
    public = {
        name
        for name, member in inspect.getmembers(holds, inspect.isfunction)
        if member.__module__ == holds.__name__ and not name.startswith("_")
    }

    assert public == {"place_hold"}
