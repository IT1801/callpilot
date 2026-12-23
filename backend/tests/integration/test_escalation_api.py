"""The supervisor's escalation inbox and handover summary over HTTP."""

import json
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.conversation import lines
from callpilot.escalation.models import Escalation, EscalationReason, EscalationStatus
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import demo_call, wait_until

FULL_ACCOUNT_NUMBERS = ["501200004821", "501200007364", "501200002095"]
CARD_KEYS = {
    "id",
    "callId",
    "customerName",
    "maskedAccount",
    "tier",
    "reason",
    "reasonText",
    "status",
    "waitingSince",
    "waitSeconds",
    "waitStoppedAt",
    "takenOverBy",
    "takenOverById",
    "isUrgent",
    "cardBlockIntent",
}
SUMMARY_KEYS = {
    "aiSummary",
    "verificationTimeline",
    "agentActions",
    "lastTurns",
    "suggestedNextStep",
    "cardBlock",
}


def add_escalation(
    demo_app,
    escalation_id: str,
    waiting_for_seconds: int = 0,
    customer_id: str = "cust-aarav",
    status: EscalationStatus = EscalationStatus.WAITING,
    reason: EscalationReason = EscalationReason.HUMAN_REQUESTED,
    tier: str = "T0",
) -> None:
    with Session(demo_app.engine) as db:
        db.add(
            Escalation(
                id=escalation_id,
                call_id=f"call-{escalation_id}",
                customer_id=customer_id,
                reason=reason,
                status=status,
                tier=tier,
                waiting_since=demo_app.clock() - timedelta(seconds=waiting_for_seconds),
                reason_text="The caller asked to speak to a person.",
                ai_summary="The caller asked for a person.",
                suggested_next_step="Ask how you can help.",
                handover={
                    "verification_timeline": [
                        {
                            "check": "Date of birth and last 4 digits of account number",
                            "result": "passed",
                            "at_ist": "2026-03-02T15:30:00+05:30",
                        }
                    ],
                    "agent_actions": ["Asked for verification details"],
                    "last_turns": [{"speaker": "customer", "text": "a person please"}],
                },
            )
        )
        db.commit()


def inbox_ids(demo_app) -> list[str]:
    response = demo_app.client.get("/api/escalations")
    assert response.status_code == 200, response.text
    return [card["id"] for card in response.json()]


# --- signed out ---


@pytest.mark.parametrize("path", ["/api/escalations", "/api/escalations/anything"])
def test_a_signed_out_visitor_cannot_read_the_inbox_or_a_summary(demo_app, path):
    add_escalation(demo_app, "esc-1")

    assert demo_app.client.get(path).status_code == 401


# --- the inbox list ---


def test_the_inbox_is_empty_when_nobody_is_waiting(demo_app):
    demo_app.sign_in()

    assert demo_app.client.get("/api/escalations").json() == []


def test_the_inbox_lists_only_waiting_and_callback_needed_escalations(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "waiting", status=EscalationStatus.WAITING)
    add_escalation(demo_app, "callback", status=EscalationStatus.CALLBACK_NEEDED)
    add_escalation(demo_app, "taken", status=EscalationStatus.TAKEN_OVER)
    add_escalation(demo_app, "done", status=EscalationStatus.RESOLVED)

    assert sorted(inbox_ids(demo_app)) == ["callback", "waiting"]


def test_the_longest_waiting_escalation_comes_first(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "short", waiting_for_seconds=30)
    add_escalation(demo_app, "longest", waiting_for_seconds=500)
    add_escalation(demo_app, "middle", waiting_for_seconds=120)

    assert inbox_ids(demo_app) == ["longest", "middle", "short"]


def test_waiting_escalations_come_before_callback_needed_ones(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "waiting-newer", waiting_for_seconds=10)
    add_escalation(
        demo_app, "callback-older", waiting_for_seconds=900, status=EscalationStatus.CALLBACK_NEEDED
    )

    assert inbox_ids(demo_app) == ["waiting-newer", "callback-older"]


def test_escalations_that_started_waiting_at_the_same_moment_keep_a_stable_order(demo_app):
    demo_app.sign_in()
    for escalation_id in ("b", "c", "a"):
        add_escalation(demo_app, escalation_id, waiting_for_seconds=60)

    assert inbox_ids(demo_app) == ["a", "b", "c"]


def test_a_card_carries_exactly_the_documented_fields(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", waiting_for_seconds=134, tier="T1")

    [card] = demo_app.client.get("/api/escalations").json()

    assert set(card) == CARD_KEYS
    assert card["customerName"] == "Aarav Mehta"
    assert card["maskedAccount"] == "XXXX 4821"
    assert card["tier"] == "T1"
    assert card["reason"] == "human_requested"
    assert card["reasonText"] == "The caller asked to speak to a person."
    assert card["status"] == "waiting"
    assert card["callId"] == "call-esc-1"


def test_a_card_reports_how_long_the_caller_has_waited_as_of_the_server_clock(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", waiting_for_seconds=134)

    [card] = demo_app.client.get("/api/escalations").json()

    assert card["waitSeconds"] == 134


def test_the_reported_wait_grows_as_the_server_clock_moves_on(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", waiting_for_seconds=10)
    demo_app.clock.advance(seconds=65)

    [card] = demo_app.client.get("/api/escalations").json()

    assert card["waitSeconds"] == 75


def test_a_wait_is_never_reported_as_negative(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", waiting_for_seconds=-30)

    [card] = demo_app.client.get("/api/escalations").json()

    assert card["waitSeconds"] == 0


def test_a_full_account_number_never_appears_in_the_inbox(demo_app):
    demo_app.sign_in()
    for index, customer in enumerate(["cust-aarav", "cust-diya", "cust-rohan"]):
        add_escalation(demo_app, f"esc-{index}", customer_id=customer)

    body = demo_app.client.get("/api/escalations").text

    for number in FULL_ACCOUNT_NUMBERS:
        assert number not in body


# --- one escalation's handover summary ---


def test_a_summary_carries_the_card_fields_plus_the_handover_summary(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", waiting_for_seconds=20)

    detail = demo_app.client.get("/api/escalations/esc-1").json()

    assert set(detail) == CARD_KEYS | {"handoverSummary"}
    assert set(detail["handoverSummary"]) == SUMMARY_KEYS
    assert detail["maskedAccount"] == "XXXX 4821"
    assert detail["waitSeconds"] == 20


def test_a_summary_returns_the_stored_timeline_actions_turns_and_next_step(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1")

    summary = demo_app.client.get("/api/escalations/esc-1").json()["handoverSummary"]

    assert summary == {
        "aiSummary": "The caller asked for a person.",
        "verificationTimeline": [
            {
                "check": "Date of birth and last 4 digits of account number",
                "result": "passed",
                "atIst": "2026-03-02T15:30:00+05:30",
            }
        ],
        "agentActions": ["Asked for verification details"],
        "lastTurns": [{"speaker": "customer", "text": "a person please"}],
        "suggestedNextStep": "Ask how you can help.",
        "cardBlock": None,
    }


def test_a_summary_can_still_be_opened_once_the_escalation_has_left_the_inbox(demo_app):
    demo_app.sign_in()
    add_escalation(demo_app, "esc-1", status=EscalationStatus.RESOLVED)

    assert demo_app.client.get("/api/escalations/esc-1").status_code == 200


def test_asking_for_an_escalation_that_does_not_exist_returns_404(demo_app):
    demo_app.sign_in()

    response = demo_app.client.get("/api/escalations/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {"detail": "Escalation not found."}


# --- a real call end to end ---


@pytest.fixture
def failed_verification_call(make_demo_app):
    """A call where the caller gave a full account number and wrong details, then was handed over."""
    wrong = {"date_of_birth": "1990-03-17", "account_last_four": "9999"}
    demo_app = make_demo_app(
        llm_replies=["Could you give me your details?", FakeToolCall("collect_verification", wrong)]
    )
    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        for utterance in (
            "yes",
            "I am Aarav and my account number is 501200004821",
            "my date of birth is 17 March 1990, last four digits 9999",
        ):
            call.say(utterance)
            call.wait_for_transcript(len(call.transcript) + 2)
        wait_until(lambda: _escalation_count(demo_app) == 1, "the escalation")
    demo_app.sign_in()
    return demo_app


def _escalation_count(demo_app) -> int:
    with Session(demo_app.engine) as db:
        return len(db.exec(select(Escalation)).all())


def open_the_only_escalation(demo_app) -> dict:
    [card] = demo_app.client.get("/api/escalations").json()
    return demo_app.client.get(f"/api/escalations/{card['id']}").json()


def test_the_summary_of_a_real_call_never_shows_the_account_number_or_what_was_said_to_verify(
    failed_verification_call,
):
    body = json.dumps(open_the_only_escalation(failed_verification_call))

    for private in ("501200004821", "1990", "17 March", "9999"):
        assert private not in body


def test_the_summary_of_a_real_call_shows_the_masked_account_the_failed_check_and_the_reason(
    failed_verification_call,
):
    detail = open_the_only_escalation(failed_verification_call)

    assert detail["maskedAccount"] == "XXXX 4821"
    assert (detail["reason"], detail["tier"]) == ("verification_failed", "T0")
    [check] = detail["handoverSummary"]["verificationTimeline"]
    assert check["result"] == "failed"
    assert check["atIst"] == "2026-03-02T15:30:00+05:30"


def test_the_last_turns_of_a_real_call_are_the_six_most_recent_oldest_first(
    failed_verification_call,
):
    turns = open_the_only_escalation(failed_verification_call)["handoverSummary"]["lastTurns"]

    assert [turn["speaker"] for turn in turns] == [
        "customer",
        "ai",
        "customer",
        "ai",
        "customer",
        "ai",
    ]
    assert turns[0]["text"] == "yes"
    assert turns[-1]["text"] == lines.COULD_NOT_VERIFY


def test_a_real_call_escalation_stays_in_the_inbox_after_the_caller_left_with_the_reason_in_words(
    failed_verification_call,
):
    [card] = failed_verification_call.client.get("/api/escalations").json()

    assert card["status"] == "callback_needed"
    assert card["reasonText"] == "The caller could not be verified."
    assert card["customerName"] == "Aarav Mehta"
