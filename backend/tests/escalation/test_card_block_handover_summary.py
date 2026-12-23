"""What a supervisor reads about a card-block call: the intent, the passcode steps, the card status."""

import json

import pytest
from sqlmodel import Session

from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.summary import render_context, template_narrative
from callpilot.dashboard.escalation_queries import find_escalation_detail
from callpilot.escalation.service import EscalationService
from callpilot.verification.policy import Action
from tests.card_support import FIRST_CODE, SECOND_CODE, CardBench

PASSCODE_CHECK = "One-time passcode"
FIFTEEN_THIRTY_IST = "2026-03-02T15:30:00+05:30"
FIFTEEN_THIRTY_FIVE_IST = "2026-03-02T15:35:00+05:30"
FIFTEEN_FORTY_IST = "2026-03-02T15:40:00+05:30"


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def hand_over(bench: CardBench) -> dict:
    """The escalation detail as the dashboard serves it, for the call as it stands now."""
    context = bench.handover_context()
    service = EscalationService(bench.engine, bench.audit, lambda event: None, bench.clock)
    escalation_id = service.create(
        bench.session.call_id,
        bench.customer_id,
        context,
        template_narrative(context),
        bench.clock(),
    )
    with Session(bench.engine) as db:
        detail = find_escalation_detail(db, escalation_id, bench.clock())
    return detail.model_dump(by_alias=True, mode="json")


def passcode_steps(detail: dict) -> list[tuple[str, str]]:
    return [
        (entry["result"], entry["atIst"])
        for entry in detail["handoverSummary"]["verificationTimeline"]
        if entry["check"] == PASSCODE_CHECK
    ]


def expire_the_code(bench: CardBench) -> None:
    bench.clock.advance(minutes=5)
    PasscodeExpiryWatch(bench.session, bench.environment, bench.clock).next_action()


# --- the card-block section ---


@pytest.mark.parametrize("intent", ["lost", "stolen", "suspected_fraud"])
def test_the_summary_shows_the_intent_and_that_the_card_is_not_blocked(bench, intent):
    bench.reach_passcode_step(intent)
    bench.enter("000000")

    detail = hand_over(bench)

    assert detail["handoverSummary"]["cardBlock"] == {
        "intent": intent,
        "statusLabel": "Card not blocked",
    }


def test_the_summary_says_card_blocked_when_a_person_is_asked_for_after_the_block(bench):
    bench.reach_confirmation()
    bench.run_code_action(Action.BLOCK_CARD)
    bench.run("request_human")

    detail = hand_over(bench)

    assert detail["handoverSummary"]["cardBlock"] == {
        "intent": "lost",
        "statusLabel": "Card blocked",
    }


def test_the_summary_of_a_call_that_never_asked_to_block_has_no_card_block_section(bench):
    bench.verify()
    bench.run("request_human")

    detail = hand_over(bench)

    assert detail["handoverSummary"]["cardBlock"] is None
    assert detail["isUrgent"] is False
    assert detail["cardBlockIntent"] is None


def test_the_inbox_card_of_a_failed_card_block_call_is_urgent_with_its_intent(bench):
    bench.reach_passcode_step("stolen")
    bench.enter("000000")

    detail = hand_over(bench)

    assert (detail["isUrgent"], detail["cardBlockIntent"]) == (True, "stolen")


def test_the_ai_summary_names_the_intent_and_that_the_card_is_not_blocked(bench):
    bench.reach_passcode_step("suspected_fraud")
    bench.enter("000000")

    summary = hand_over(bench)["handoverSummary"]["aiSummary"]

    assert "suspected fraud" in summary
    assert "Card not blocked" in summary


def test_the_agent_actions_show_the_card_block_request_and_the_new_code(bench):
    bench.reach_passcode_step()
    bench.run("resend_passcode")
    bench.enter("000000")

    actions = hand_over(bench)["handoverSummary"]["agentActions"]

    assert "Started a card block request" in actions
    assert "Sent a new one-time passcode" in actions


# --- the passcode step in the timeline ---


def test_a_wrong_code_shows_sent_then_wrong_with_ist_times(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=2)
    bench.enter("000000")

    assert passcode_steps(hand_over(bench)) == [
        ("sent", FIFTEEN_THIRTY_IST),
        ("wrong", "2026-03-02T15:32:00+05:30"),
    ]


def test_a_passed_code_shows_sent_then_passed(bench):
    bench.reach_confirmation()
    bench.session.mark_awaiting_human()

    steps = passcode_steps(hand_over(bench))

    assert steps == [("sent", FIFTEEN_THIRTY_IST), ("passed", FIFTEEN_THIRTY_IST)]


def test_each_timeline_entry_names_the_check_the_result_and_the_ist_time(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)
    bench.enter("000000")
    bench.run_code_action(Action.REQUEST_HUMAN)

    timeline = hand_over(bench)["handoverSummary"]["verificationTimeline"]

    assert timeline == [
        {"check": PASSCODE_CHECK, "result": "sent", "atIst": FIFTEEN_THIRTY_IST},
        {"check": PASSCODE_CHECK, "result": "expired", "atIst": FIFTEEN_THIRTY_FIVE_IST},
    ]


def test_a_new_code_shows_two_sent_entries(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=1)
    bench.run("resend_passcode")
    bench.enter("000000")

    results = [result for result, _ in passcode_steps(hand_over(bench))]

    assert results == ["sent", "sent", "wrong"]


def test_an_expiry_then_a_new_code_then_a_second_expiry_shows_both_expiries(bench):
    bench.reach_passcode_step()
    expire_the_code(bench)
    bench.run_code_action(Action.RESEND_PASSCODE)
    expire_the_code(bench)

    steps = passcode_steps(hand_over(bench))

    assert steps == [
        ("sent", FIFTEEN_THIRTY_IST),
        ("expired", FIFTEEN_THIRTY_FIVE_IST),
        ("sent", FIFTEEN_THIRTY_FIVE_IST),
        ("expired", FIFTEEN_FORTY_IST),
    ]


def test_an_expiry_the_caller_turned_down_a_new_code_for_is_shown_once(bench):
    bench.reach_passcode_step()
    expire_the_code(bench)
    bench.run_code_action(Action.REQUEST_HUMAN)

    steps = passcode_steps(hand_over(bench))

    assert steps == [("sent", FIFTEEN_THIRTY_IST), ("expired", FIFTEEN_THIRTY_FIVE_IST)]


def test_an_expiry_met_by_both_the_watch_and_a_late_keypad_entry_is_shown_once(bench):
    bench.reach_passcode_step()
    expire_the_code(bench)
    bench.enter(FIRST_CODE)
    bench.run_code_action(Action.REQUEST_HUMAN)

    steps = passcode_steps(hand_over(bench))

    assert [result for result, _ in steps] == ["sent", "expired"]


def test_a_mismatch_before_the_code_shows_no_passcode_step(bench):
    bench.ask_to_block()
    bench.verify(last_four="0000")

    assert passcode_steps(hand_over(bench)) == []


# --- the code never appears in what the supervisor reads ---


def failed_with_a_wrong_code(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.enter(SECOND_CODE)


def failed_with_the_old_code_after_a_resend(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.run("resend_passcode")
    bench.enter(FIRST_CODE)


def expired_twice(bench: CardBench) -> None:
    bench.reach_passcode_step()
    expire_the_code(bench)
    bench.run_code_action(Action.RESEND_PASSCODE)
    expire_the_code(bench)


def turned_down_a_new_code(bench: CardBench) -> None:
    bench.reach_passcode_step()
    expire_the_code(bench)
    bench.run_code_action(Action.REQUEST_HUMAN)


def asked_for_a_person_while_typing(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.run("request_human")


PATHS = [
    failed_with_a_wrong_code,
    failed_with_the_old_code_after_a_resend,
    expired_twice,
    turned_down_a_new_code,
    asked_for_a_person_while_typing,
]


@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_neither_code_appears_in_the_dashboard_view_of_the_handover(bench, path):
    path(bench)

    dashboard_view = json.dumps(hand_over(bench))

    assert FIRST_CODE not in dashboard_view
    assert SECOND_CODE not in dashboard_view


@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_neither_code_appears_in_the_text_given_to_the_summary_model(bench, path):
    path(bench)

    rendered = render_context(bench.handover_context())

    assert FIRST_CODE not in rendered
    assert SECOND_CODE not in rendered


@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_neither_code_appears_in_the_template_summary_reason_or_next_step(bench, path):
    path(bench)

    narrative = template_narrative(bench.handover_context())

    written = f"{narrative.reason_text} {narrative.ai_summary} {narrative.suggested_next_step}"
    assert FIRST_CODE not in written
    assert SECOND_CODE not in written
