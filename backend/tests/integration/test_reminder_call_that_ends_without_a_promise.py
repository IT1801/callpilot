"""An outbound reminder call that does not reach a promise ends safely and records why."""

import pytest
from sqlmodel import Session, select

from callpilot.collections.models import CampaignStatus, FinalState
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    OVERDUE_STATEMENT_START,
    audit_rows,
    borrowers,
    campaign_status,
    outbox_bodies,
    promises,
    reminder_call,
    wait_for_run_to_end,
    wait_for_the_attempt_to_settle,
)
from tests.support import wait_until

NOT_AVAILABLE = (AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)


@pytest.fixture
def aarav_app(make_shared_loop_app):
    return make_shared_loop_app(llm_brain=demo_reply)


def the_escalation(demo) -> Escalation:
    wait_until(lambda: _escalations(demo), "the escalation to be created")
    return _escalations(demo)[0]


def _escalations(demo) -> list[Escalation]:
    with Session(demo.engine) as db:
        return list(db.exec(select(Escalation)))


def outcome_of(attempt) -> tuple[AttemptOutcome, OutcomeDetail | None]:
    return attempt.outcome, attempt.detail


# --- who answered ---


@pytest.mark.parametrize("answer", ["she's out right now", "I'm his brother", "I'm his wife"])
def test_a_borrower_who_is_not_available_or_a_third_party_ends_the_call_as_not_available(
    aarav_app, answer
):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say(answer)
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert reminder.ai_lines()[-1] == outbound_lines.NOT_AVAILABLE_GOODBYE
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == NOT_AVAILABLE
    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is None


def test_a_wrong_number_is_apologised_to_and_the_borrower_is_marked_wrong_number(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("wrong number")
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert reminder.ai_lines()[-1] == "I'm sorry for the mix-up. Goodbye."
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.WRONG_NUMBER,
    )
    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is FinalState.WRONG_NUMBER
    assert campaign_status(aarav_app, reminder.campaign_id) == CampaignStatus.FINISHED.value


def test_asking_why_before_saying_who_they_are_gets_the_deferral_and_the_call_goes_on(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("why are you calling")
        asked_why = reminder.ai_lines()[-1]
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert asked_why == "I can share that once I've confirmed I'm speaking with Aarav."
    assert reminder.ai_lines()[-1] == outbound_lines.NOT_AVAILABLE_GOODBYE


def test_an_unclear_answer_is_asked_once_more_and_a_second_unclear_answer_is_not_available(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("hmm")
        reminder.say("hmm")
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert reminder.ai_lines()[-2:] == [
        "Sorry, I didn't catch that. Am I speaking with Aarav?",
        outbound_lines.NOT_AVAILABLE_GOODBYE,
    ]
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == NOT_AVAILABLE


def test_an_unclear_answer_then_its_me_goes_on_to_verification(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("hmm")
        reminder.say("it's me")

    assert reminder.ai_lines()[-1] == lines.ASK_FOR_BOTH_ITEMS


def test_a_borrower_who_is_not_available_is_asked_nothing_more_and_told_nothing(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert reminder.ai_lines() == [
        reminder.ai_lines()[0],
        "Thank you. May I speak with Aarav?",
        "Thank you, we'll try another time.",
    ]
    assert outbox_bodies(aarav_app) == []
    assert audit_rows(aarav_app, "verification.result") == []


def test_a_not_available_borrower_stays_eligible_and_the_campaign_goes_back_to_ready(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()
        wait_for_run_to_end(aarav_app, reminder.campaign_id)

    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is None
    assert campaign_status(aarav_app, reminder.campaign_id) == CampaignStatus.READY.value


# --- consent ---


def test_a_borrower_who_refuses_recording_goes_to_a_person_and_the_outcome_is_consent_refused(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.call.say("no")
        reminder.call.wait_for_transcript(3)
        escalation = the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines()[1] == "I understand. I'll connect you to a person now."
    assert escalation.reason is EscalationReason.CONSENT_REFUSED
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.CONSENT_REFUSED,
    )


# --- verification ---


def test_a_date_of_birth_mismatch_is_not_retried_and_goes_to_a_person_without_a_passcode(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("my date of birth is 1990-01-01 and the last four digits are 4821")
        escalation = the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert lines.COULD_NOT_VERIFY in reminder.ai_lines()
    assert escalation.reason is EscalationReason.VERIFICATION_FAILED
    assert escalation.is_urgent is False
    assert outbox_bodies(aarav_app) == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.VERIFICATION_FAILED,
    )


def test_a_digits_mismatch_goes_to_a_person_and_the_overdue_statement_is_never_spoken(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("my date of birth is 1988-04-12 and the last four digits are 0000")
        the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert not any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())
    assert (
        outcome_of(wait_for_the_attempt_to_settle(aarav_app))[1]
        is OutcomeDetail.VERIFICATION_FAILED
    )


def test_a_wrong_passcode_goes_to_a_person_not_urgent_and_the_overdue_statement_is_never_spoken(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.give_the_verification_items()
        reminder.type_the_code_from_the_text(digits="000000")
        escalation = the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert lines.COULD_NOT_VERIFY in reminder.ai_lines()
    assert escalation.reason is EscalationReason.VERIFICATION_FAILED
    assert escalation.is_urgent is False
    assert not any(OVERDUE_STATEMENT_START in line for line in reminder.ai_lines())
    assert promises(aarav_app) == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.VERIFICATION_FAILED,
    )


# --- the promise ---


LATEST_DATE_LINE = (
    "I can only take a promise for a date up to 13 January 2027. "
    "On which date, from today up to then, will you pay?"
)
ABOVE_OVERDUE_LINE = (
    "The overdue amount is ₹36,900, so I can't take a promise for more than that. "
    "How much will you pay?"
)
ASK_AGAIN_LINE = "Sorry, I didn't get that. How much will you pay, and on what date?"


@pytest.mark.parametrize(
    ("promise_said", "reask_line"),
    [
        ("5000 by 2027-03-01", LATEST_DATE_LINE),
        ("5000 by 2026-12-01", LATEST_DATE_LINE),
        ("50000 by 2027-01-10", ABOVE_OVERDUE_LINE),
        ("0 by 2027-01-10", ASK_AGAIN_LINE),
    ],
)
def test_a_promise_outside_the_limits_is_asked_again_once_then_gives_no_promise_and_offers_a_person(
    aarav_app, promise_said, reask_line
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(promise_said)
        first_reply = reminder.ai_lines()[-1]
        reminder.say(promise_said)
        reminder.say("yes a person please")
        escalation = the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert first_reply == reask_line
    assert reminder.ai_lines().count(outbound_lines.NO_PROMISE_OFFER_PERSON) == 1
    assert promises(aarav_app) == []
    assert escalation.reason is EscalationReason.UNRESOLVED
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NO_PROMISE,
    )
    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is None


BOTH_LIMITS_LINE = (
    "I can only take a promise for a date up to 13 January 2027, and the overdue amount is "
    "₹36,900, so I can't take more than that. How much will you pay, and on what date?"
)


def test_when_both_limits_are_broken_the_borrower_hears_the_combined_line_once_then_a_valid_answer_is_recorded(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("50000 by 2027-03-01")
        reminder.say("5000 by 2027-01-10")
        reminder.say("yes")
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines().count(BOTH_LIMITS_LINE) == 1
    assert outbound_lines.NO_PROMISE_OFFER_PERSON not in reminder.ai_lines()
    [promise] = promises(aarav_app)
    assert (promise.amount_rupees, promise.promised_for.isoformat()) == (5000, "2027-01-10")


def test_when_both_limits_are_broken_and_the_second_answer_is_still_out_of_range_it_is_no_promise(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("50000 by 2027-03-01")
        reminder.say("50000 by 2027-01-10")
        reminder.say("a person please")
        the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines().count(BOTH_LIMITS_LINE) == 1
    assert outbound_lines.NO_PROMISE_OFFER_PERSON in reminder.ai_lines()
    assert promises(aarav_app) == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NO_PROMISE,
    )


def test_a_bad_first_answer_then_a_good_second_answer_is_read_back_and_recorded(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-03-01")
        reminder.say("5000 by 2027-01-10")
        reminder.say("yes")
        reminder.wait_for_the_server_to_hang_up()

    assert outbound_lines.NO_PROMISE_OFFER_PERSON not in reminder.ai_lines()
    [promise] = promises(aarav_app)
    assert (promise.amount_rupees, promise.is_partial) == (5000, True)


def test_a_no_at_the_read_back_asks_again_and_a_second_no_gives_no_promise_and_offers_a_person(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-10")
        reminder.say("no")
        asked_again = reminder.ai_lines()[-1]
        reminder.say("3000 by 2027-01-12")
        reminder.say("no")
        reminder.say("a person please")
        the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert asked_again == "No problem. How much will you pay, and on what date?"
    assert reminder.ai_lines().count(outbound_lines.NO_PROMISE_OFFER_PERSON) == 1
    assert promises(aarav_app) == []
    assert audit_rows(aarav_app, "promise.recorded") == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NO_PROMISE,
    )


def test_a_no_then_a_different_promise_and_a_yes_records_the_new_promise(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-10")
        reminder.say("no")
        reminder.say("3000 by 2027-01-12")
        reminder.say("yes")
        reminder.wait_for_the_server_to_hang_up()

    [promise] = promises(aarav_app)
    assert (promise.amount_rupees, promise.promised_for.isoformat()) == (3000, "2027-01-12")


def test_an_unclear_answer_to_the_read_back_is_read_back_once_more_and_a_second_counts_as_no(
    aarav_app,
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-10")
        reminder.say("hmm let me think")
        reminder.say("hmm")

    assert (
        reminder.ai_lines().count(
            "Sorry, I didn't catch that. Just to confirm: you will pay ₹5,000 on 10 January 2027. "
            "Is that right? Please say yes or no."
        )
        == 1
    )
    assert reminder.ai_lines()[-1] == "No problem. How much will you pay, and on what date?"
    assert promises(aarav_app) == []


def test_a_borrower_who_cannot_commit_gets_no_promise_and_is_offered_a_person(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("I can't commit to anything")
        reminder.say("a person please")
        the_escalation(aarav_app)
        reminder.wait_for_the_server_to_hang_up()

    assert outbound_lines.NO_PROMISE_OFFER_PERSON in reminder.ai_lines()
    assert promises(aarav_app) == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NO_PROMISE,
    )


def test_a_borrower_who_says_it_is_not_a_good_time_hears_a_goodbye_and_the_call_ends(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("not a good time")
        reminder.wait_for_the_server_to_hang_up()

    assert reminder.ai_lines()[-1] == "I'm sorry for the trouble. We'll try another time. Goodbye."
    assert promises(aarav_app) == []
    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NO_PROMISE,
    )


@pytest.mark.parametrize(
    ("promise_said", "amount", "is_partial"),
    [("5000 by 2027-01-10", 5000, True), ("36900 by 2027-01-10", 36900, False)],
)
def test_a_promise_below_the_overdue_amount_is_recorded_as_partial_and_the_full_amount_is_not(
    aarav_app, promise_said, amount, is_partial
):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(promise_said)
        reminder.say("yes")
        reminder.wait_for_the_server_to_hang_up()

    [promise] = promises(aarav_app)
    assert (promise.amount_rupees, promise.is_partial) == (amount, is_partial)


def test_a_yes_with_something_extra_is_not_taken_as_a_yes(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-10")
        reminder.say("yes but wait I need to check")

    assert promises(aarav_app) == []
    assert not any("I've noted" in line for line in reminder.ai_lines())


# --- hanging up ---


def test_a_borrower_who_hangs_up_during_the_call_is_connected_with_the_borrower_hung_up(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.agree_to_recording()

    assert outcome_of(wait_for_the_attempt_to_settle(aarav_app)) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.BORROWER_HUNG_UP,
    )
    wait_for_run_to_end(aarav_app, reminder.campaign_id)
    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is None


def test_a_borrower_who_hangs_up_after_the_overdue_statement_records_no_promise(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()

    assert (
        outcome_of(wait_for_the_attempt_to_settle(aarav_app))[1] is OutcomeDetail.BORROWER_HUNG_UP
    )
    assert promises(aarav_app) == []
