"""A reminder call where the borrower disputes or asks to stop: noted, held for good, handed to a person."""

import pytest
from sqlmodel import Session, select

from callpilot.collections.contact_rules import SKIP_LABELS, SkipReason
from callpilot.collections.models import CampaignStatus, ContactHold, FinalState, HoldReason
from callpilot.conversation import outbound_lines
from callpilot.conversation.outbound import AttemptOutcome
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    attempts,
    audit_rows,
    borrowers,
    campaign_status,
    create_campaign,
    outbox_bodies,
    reminder_call,
    start_run,
    wait_for_run_to_end,
    wait_for_the_attempt_to_settle,
)
from tests.support import wait_until

DIYA = "cust-diya"
DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
DISPUTE_REPLY = (
    "I've noted your dispute. A person will review it. "
    "Would you like me to connect you to a person now, or would you prefer a callback?"
)
STOP_REPLY = (
    "I've noted that. You won't receive more reminder calls. "
    "Would you like me to connect you to a person now, or would you prefer a callback?"
)
CALLBACK_LINES = [outbound_lines.CALLBACK_ARRANGED, outbound_lines.CALLBACK_GOODBYE]

REQUESTS = {
    "dispute": ("I dispute this", DISPUTE_REPLY, HoldReason.DISPUTE, EscalationReason.DISPUTE),
    "stop calling": ("stop calling me", STOP_REPLY, HoldReason.STOP_CALLING, EscalationReason.STOP_CALLING),
}  # fmt: skip


@pytest.fixture
def demo(make_shared_loop_app):
    return make_shared_loop_app(llm_brain=demo_reply)


def escalations(demo) -> list[Escalation]:
    with Session(demo.engine) as db:
        return list(db.exec(select(Escalation)))


def the_escalation(demo) -> Escalation:
    wait_until(lambda: escalations(demo), "the escalation to be created")
    return escalations(demo)[0]


def wait_for_status(demo, status: EscalationStatus) -> Escalation:
    wait_until(
        lambda: escalations(demo) and escalations(demo)[0].status is status,
        f"the escalation to be {status.value}",
    )
    return escalations(demo)[0]


def holds(demo) -> list[ContactHold]:
    with Session(demo.engine) as db:
        return list(db.exec(select(ContactHold)))


# --- the moment the request is made, in each state after the right-party check ---

MOMENTS = {
    "before verification": lambda reminder: reminder.confirm_it_is_them(),
    "while waiting for the code": lambda reminder: reminder.give_the_verification_items(),
    "at the overdue statement": lambda reminder: reminder.reach_the_overdue_statement(),
}


@pytest.mark.parametrize("request_kind", list(REQUESTS))
@pytest.mark.parametrize("moment", list(MOMENTS))
def test_a_request_gets_the_exact_reply_and_a_permanent_hold_and_opted_out(
    demo, moment, request_kind
):
    said, reply, reason, _ = REQUESTS[request_kind]

    with reminder_call(demo) as reminder:
        MOMENTS[moment](reminder)
        reminder.say(said)
        spoken = reminder.ai_lines()[-1]

    assert spoken == reply
    [hold] = holds(demo)
    assert (hold.customer_id, hold.reason) == (AARAV, reason)
    assert borrowers(demo, reminder.campaign_id)[0].final_state is FinalState.OPTED_OUT
    attempt = wait_for_the_attempt_to_settle(demo)
    assert (attempt.outcome, attempt.detail) == (AttemptOutcome.OPTED_OUT, None)


@pytest.mark.parametrize("request_kind", list(REQUESTS))
def test_the_reply_after_the_overdue_statement_does_not_repeat_the_amount(demo, request_kind):
    said, *_ = REQUESTS[request_kind]

    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        statement_count = len([line for line in reminder.ai_lines() if "₹36,900" in line])
        reminder.say(said)

    after = [line for line in reminder.ai_lines() if "₹36,900" in line]
    assert len(after) == statement_count == 1


@pytest.mark.parametrize("said", ["stop calling me", "I dispute this"])
def test_while_checking_who_answered_the_request_is_not_taken_and_no_hold_is_placed(demo, said):
    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        reminder.say(said)

    assert holds(demo) == []
    assert reminder.ai_lines()[-1] == "Sorry, I didn't catch that. Am I speaking with Aarav?"


@pytest.mark.parametrize(
    "said", ["don't stop calling", "I'm not disputing this", "I can't pay right now"]
)
def test_a_negation_or_hesitation_places_no_hold_and_the_call_goes_on(demo, said):
    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.call.say(said)
        reminder.call.wait_for_transcript(len(reminder.call.transcript) + 1)

    assert holds(demo) == []
    assert escalations(demo) == []
    assert borrowers(demo, reminder.campaign_id)[0].final_state is None


# --- the escalation ---


@pytest.mark.parametrize("request_kind", list(REQUESTS))
def test_either_request_creates_a_non_urgent_escalation_with_its_own_reason(demo, request_kind):
    said, _, _, reason = REQUESTS[request_kind]

    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say(said)
        reminder.say("no thanks")
        reminder.wait_for_the_server_to_hang_up()

    escalation = the_escalation(demo)
    assert escalation.reason is reason
    assert escalation.is_urgent is False
    demo.sign_in()
    [card] = demo.client.get("/api/escalations").json()
    assert (card["reason"], card["isUrgent"]) == (reason.value, False)


def test_declining_a_person_arranges_a_callback_says_goodbye_and_marks_callback_needed(demo):
    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("I dispute this")
        reminder.say("no thanks")
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines()[-2:] == CALLBACK_LINES
    assert (
        wait_for_status(demo, EscalationStatus.CALLBACK_NEEDED).reason is EscalationReason.DISPUTE
    )


def test_asking_for_a_callback_marks_callback_needed_even_with_a_supervisor_free(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        with demo.free_supervisor():
            reminder.say("stop calling me")
            reminder.say("a callback please")
            reminder.wait_for_the_server_to_hang_up()

    assert wait_for_status(demo, EscalationStatus.CALLBACK_NEEDED).reason is (
        EscalationReason.STOP_CALLING
    )


def test_with_no_supervisor_free_a_person_now_still_ends_as_callback_needed(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("I dispute this")
        reminder.say("yes connect me now")
        reminder.wait_for_the_server_to_hang_up()

    assert wait_for_status(demo, EscalationStatus.CALLBACK_NEEDED).is_urgent is False


def test_with_a_supervisor_free_a_person_now_waits_for_them_instead_of_a_callback(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        with demo.free_supervisor():
            reminder.say("I dispute this")
            reminder.say("yes connect me now")
            escalation = the_escalation(demo)

    assert escalation.reason is EscalationReason.DISPUTE
    assert escalation.status is EscalationStatus.WAITING


@pytest.mark.parametrize("request_kind", list(REQUESTS))
def test_a_borrower_who_hangs_up_after_the_request_still_leaves_a_callback_needed_escalation(
    demo, request_kind
):
    said, _, reason, _ = REQUESTS[request_kind]
    reason_expected = REQUESTS[request_kind][3]

    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say(said)

    escalation = wait_for_status(demo, EscalationStatus.CALLBACK_NEEDED)
    assert escalation.reason is reason_expected
    assert escalation.is_urgent is False
    assert wait_for_the_attempt_to_settle(demo).outcome is AttemptOutcome.OPTED_OUT
    wait_for_run_to_end(demo, reminder.campaign_id)
    assert reason is not None


# --- audit ---


@pytest.mark.parametrize(
    ("moment", "tier"),
    [
        ("before verification", "T0"),
        ("while waiting for the code", "T1"),
        ("at the overdue statement", "T2"),
    ],
)
def test_every_request_is_audited_with_the_tier_at_the_time_and_the_ist_time(demo, moment, tier):
    demo.clock.now = TODAY_AT_TEN_UTC

    with reminder_call(demo) as reminder:
        MOMENTS[moment](reminder)
        reminder.say("I dispute this")

    [event] = audit_rows(demo, "contact_hold.placed")
    assert event.occurred_at_ist == "2026-12-30T15:30:00+05:30"
    assert event.call_id is not None
    assert event.details == {
        "customer_id": AARAV,
        "campaign_id": reminder.campaign_id,
        "reason": "dispute",
        "tier": tier,
    }


def test_the_first_request_wins_the_hold_and_the_second_is_audited(demo):
    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("I dispute this")
        reminder.say("hmm")
        reminder.say("and stop calling me")

    [hold] = holds(demo)
    events = audit_rows(demo, "contact_hold.placed")
    assert hold.reason is HoldReason.DISPUTE
    assert [e.details["reason"] for e in events] == ["dispute", "stop_calling"]
    assert reminder.ai_lines().count(STOP_REPLY) == 1


# --- a held borrower is skipped everywhere, with the right label ---


@pytest.mark.parametrize("request_kind", list(REQUESTS))
def test_in_the_original_campaign_the_row_shows_opted_out_not_the_hold_label(demo, request_kind):
    said, *_ = REQUESTS[request_kind]

    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say(said)
    wait_for_run_to_end(demo, reminder.campaign_id)

    demo.sign_in()
    [row] = demo.client.get(f"/api/campaigns/{reminder.campaign_id}").json()["borrowers"]
    assert row["lastOutcome"] == "opted_out"
    assert row["lastDetail"] is None
    assert row["skipReason"] is None
    assert campaign_status(demo, reminder.campaign_id) == CampaignStatus.FINISHED.value


@pytest.mark.parametrize(
    ("request_kind", "skip"),
    [("dispute", SkipReason.ON_HOLD_DISPUTE), ("stop calling", SkipReason.ON_HOLD_STOP_CALLING)],
)
def test_a_campaign_created_later_skips_the_borrower_with_the_hold_label_and_dials_nobody(
    demo, request_kind, skip
):
    said, *_ = REQUESTS[request_kind]
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say(said)
    wait_for_run_to_end(demo, reminder.campaign_id)
    before = len(attempts(demo))
    demo.clock.advance(days=30)
    later = create_campaign(demo, AARAV_ROW, name="A much later wave")
    phone = FakeSoftphone(demo, AARAV).open()

    demo.sign_in()
    assert start_run(demo, later).status_code == 202
    wait_for_run_to_end(demo, later)

    assert phone.rings == []
    assert len(attempts(demo)) == before
    [row] = demo.client.get(f"/api/campaigns/{later}").json()["borrowers"]
    assert row["skipReason"] == SKIP_LABELS[skip]
    assert row["skipReason"] in ("Skipped: on hold (dispute)", "Skipped: on hold (stop calling)")
    assert row["nextEligibleIst"] is None
    phone.close()


def test_a_run_already_in_progress_skips_a_borrower_who_is_put_on_hold_before_their_turn(demo):
    demo.clock.now = TODAY_AT_TEN_UTC
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone, diya_phone = FakeSoftphone(demo, AARAV).open(), FakeSoftphone(demo, DIYA).open()
    start_run(demo, campaign_id)
    ring = aarav_phone.wait_for_ring()
    with Session(demo.engine) as db:
        from callpilot.conversation.models import Call

        db.add(Call(id="call-held", customer_id=DIYA, started_at=TODAY_AT_TEN_UTC))
        db.commit()
        db.add(
            ContactHold(
                customer_id=DIYA,
                reason=HoldReason.STOP_CALLING,
                call_id="call-held",
                campaign_id=campaign_id,
                created_at=TODAY_AT_TEN_UTC,
            )
        )
        db.commit()

    aarav_phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)

    assert diya_phone.rings == []
    assert [a.customer_id for a in attempts(demo)] == [AARAV]
    assert borrowers(demo, campaign_id)[1].last_skip_reason == SkipReason.ON_HOLD_STOP_CALLING
    aarav_phone.close()
    diya_phone.close()


# --- before T2 nothing about the loan is said ---


def test_a_request_before_the_passcode_says_nothing_about_the_loan_and_sends_no_text(demo):
    with reminder_call(demo) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("I dispute this")
        reminder.say("no thanks")
        reminder.wait_for_the_server_to_hang_up()

    spoken = " ".join(reminder.ai_lines()).lower()
    for word in ("loan", "overdue", "36,900", "payment", "emi"):
        assert word not in spoken
    assert outbox_bodies(demo) == []


def test_a_passcode_typed_after_a_request_does_not_bring_up_the_amount(demo):
    with reminder_call(demo) as reminder:
        reminder.give_the_verification_items()
        reminder.say("stop calling me")
        reminder.type_the_code_from_the_text()

    assert reminder.ai_lines()[-1] == outbound_lines.PERSON_NOW_OR_CALLBACK
    assert not any("₹36,900" in line for line in reminder.ai_lines())


def test_a_repeat_request_straight_after_the_offer_is_recorded_audited_and_the_offer_repeated(demo):
    with reminder_call(demo) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("I dispute this")
        reminder.say("no, stop calling me")

    [hold] = holds(demo)
    events = audit_rows(demo, "contact_hold.placed")
    assert hold.reason is HoldReason.DISPUTE
    assert [e.details["reason"] for e in events] == ["dispute", "stop_calling"]
    assert reminder.ai_lines()[-1] == STOP_REPLY
