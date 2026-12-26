"""On a reminder call, a promise date is judged from today in India, and spoken dates are resolved by code."""

import pytest

from callpilot.collections.models import FinalState
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import borrowers, promises, reminder_call

LATEST_13_JAN = (
    "I can only take a promise for a date up to 13 January 2027. "
    "On which date, from today up to then, will you pay?"
)


@pytest.fixture
def aarav_app(make_shared_loop_app):
    return make_shared_loop_app(llm_brain=demo_reply)


def say_and_confirm(reminder, promise_said: str) -> None:
    reminder.reach_the_overdue_statement()
    reminder.say(promise_said)
    reminder.say("yes")
    reminder.wait_for_the_server_to_hang_up()


@pytest.mark.parametrize(
    ("promise_said", "read_back_date", "stored_date"),
    [
        ("5000 next friday", "1 January 2027", "2027-01-01"),
        ("5000 friday", "1 January 2027", "2027-01-01"),
        ("5k on the 10th", "10 January 2027", "2027-01-10"),
        ("5000 tomorrow", "31 December 2026", "2026-12-31"),
        ("5000 today", "30 December 2026", "2026-12-30"),
    ],
)
def test_a_spoken_date_is_read_back_as_resolved_by_code_and_recorded_when_confirmed(
    aarav_app, promise_said, read_back_date, stored_date
):
    with reminder_call(aarav_app) as reminder:
        say_and_confirm(reminder, promise_said)

    assert any(f"on {read_back_date}. Is that right?" in line for line in reminder.ai_lines())
    [promise] = promises(aarav_app)
    assert promise.promised_for.isoformat() == stored_date
    assert borrowers(aarav_app, reminder.campaign_id)[0].final_state is FinalState.PROMISE_TO_PAY


def test_a_date_fourteen_days_ahead_is_taken_and_fifteen_days_ahead_is_asked_again(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-14")
        too_far = reminder.ai_lines()[-1]
        reminder.say("5000 by 2027-01-13")

    assert too_far == LATEST_13_JAN
    assert "on 13 January 2027. Is that right?" in reminder.ai_lines()[-1]


def test_a_spoken_date_beyond_the_window_is_asked_again_with_the_latest_date(aarav_app):
    with reminder_call(aarav_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("5000 on the 29th")

    assert reminder.ai_lines()[-1] == LATEST_13_JAN


def test_with_a_demo_clock_offset_the_window_moves_with_the_shifted_date(make_shared_loop_app):
    demo = make_shared_loop_app(llm_brain=demo_reply, demo_clock_offset_minutes=-24 * 60)

    with reminder_call(demo) as reminder:  # shifted: 29 December in India
        reminder.reach_the_overdue_statement()
        reminder.say("5000 by 2027-01-13")
        beyond = reminder.ai_lines()[-1]
        reminder.say("5000 by 2026-12-29")

    assert beyond.startswith("I can only take a promise for a date up to 12 January 2027.")
    assert "on 29 December 2026. Is that right?" in reminder.ai_lines()[-1]
