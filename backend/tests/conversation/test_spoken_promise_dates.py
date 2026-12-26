"""A promise date said in the caller's own words is resolved by code, from today in India."""

from datetime import UTC, date, datetime

import pytest

from callpilot.clock import ist_date, shifted
from callpilot.conversation.outbound import OutboundEnvironment
from callpilot.conversation.promise_flow import parse_promise_date
from callpilot.conversation.session import SpeakExact
from callpilot.conversation.spoken_dates import resolve_spoken_date
from callpilot.conversation.states import CallState
from tests.collections_support import OutboundBench

TODAY = date(2026, 12, 30)  # a Wednesday


def resolved(text: str, today: date = TODAY) -> date | None:
    return resolve_spoken_date(text, today)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("today", date(2026, 12, 30)),
        ("I'll pay today", date(2026, 12, 30)),
        ("tomorrow", date(2026, 12, 31)),
        ("the day after tomorrow", date(2027, 1, 1)),
    ],
)
def test_today_and_tomorrow_are_counted_from_todays_date(text, expected):
    assert resolved(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Friday", date(2027, 1, 1)),
        ("next Friday", date(2027, 1, 1)),
        ("on Monday", date(2027, 1, 4)),
        ("next Monday", date(2027, 1, 4)),
        ("Thursday", date(2026, 12, 31)),
        ("Wednesday", date(2027, 1, 6)),
        ("next Wednesday", date(2027, 1, 6)),
    ],
)
def test_a_weekday_means_the_next_such_day_after_today_with_or_without_next(text, expected):
    assert resolved(text) == expected


@pytest.mark.parametrize(
    "text",
    ["the 10th", "the tenth", "10th", "tenth", "10 January", "10th of January", "January 10",
     "January 10th", "the 10th of January", "10 jan"],
)  # fmt: skip
def test_a_day_of_the_month_is_the_coming_one_and_a_named_month_is_the_next_such_date(text):
    assert resolved(text) == date(2027, 1, 10)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("the 30th", date(2026, 12, 30)),
        ("the 29th", date(2027, 1, 29)),
        ("the 31st", date(2026, 12, 31)),
        ("29 December", date(2027, 12, 29)),
        ("30 December", date(2026, 12, 30)),
        ("the twenty-first", date(2027, 1, 21)),
        ("the thirty first", date(2026, 12, 31)),
        ("10 January 2027", date(2027, 1, 10)),
        ("January 10th, 2027", date(2027, 1, 10)),
    ],
)
def test_a_day_that_has_passed_this_month_rolls_to_the_next_and_a_year_is_honoured(text, expected):
    assert resolved(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("in 3 days", date(2027, 1, 2)),
        ("in three days", date(2027, 1, 2)),
        ("after 14 days", date(2027, 1, 13)),
        ("in 15 days", date(2027, 1, 14)),
        ("in 1 day", date(2026, 12, 31)),
    ],
)
def test_in_some_days_counts_forward_from_today(text, expected):
    assert resolved(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5k on the 10th", date(2027, 1, 10)),
        ("five thousand rupees next friday", date(2027, 1, 1)),
        ("pay 5000 on 10 January", date(2027, 1, 10)),
        ("I will pay the 5000 rupees on Friday", date(2027, 1, 1)),
        ("I can do the 5k tomorrow", date(2026, 12, 31)),
    ],
)
def test_an_amount_in_the_same_sentence_is_not_mistaken_for_a_date(text, expected):
    assert resolved(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "hmm", "I'll try", "as soon as I can", "5000", "the 5k", "the 40th", "30 February"],
)
def test_nothing_is_resolved_when_no_date_is_named(text):
    assert resolved(text) is None


@pytest.mark.parametrize(
    "text",
    ["Friday or Saturday", "tomorrow or the 10th", "today, no wait, tomorrow", "in 3 days or Friday"],
)  # fmt: skip
def test_two_different_dates_in_one_answer_resolve_to_nothing(text):
    assert resolved(text) is None


def test_the_same_date_named_twice_is_still_that_date():
    assert resolved("Friday, yes Friday") == date(2027, 1, 1)


def test_the_year_rolls_over_from_the_ist_date_not_the_utc_one():
    # 18:30 UTC on 30 December is already 00:00 on 31 December in India.
    now = datetime(2026, 12, 30, 18, 30, tzinfo=UTC)

    assert resolved("tomorrow", ist_date(now)) == date(2027, 1, 1)
    assert resolved("tomorrow", ist_date(datetime(2026, 12, 30, 18, 29, 59, tzinfo=UTC))) == date(
        2026, 12, 31
    )


def test_an_iso_date_is_read_as_it_is_and_other_words_are_resolved_by_code():
    assert parse_promise_date("2027-01-10", TODAY) == date(2027, 1, 10)
    assert parse_promise_date("next friday", TODAY) == date(2027, 1, 1)
    assert parse_promise_date("banana", TODAY) is None


# --- code overrides the model's date ---


def propose(bench: OutboundBench, said: str, model_date: str, amount: int = 5000):
    bench.hear(said)
    return bench.run("propose_promise", amount_rupees=amount, promise_date=model_date)


def test_what_the_caller_said_wins_over_a_different_date_from_the_model(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    propose(bench, "5000 next friday", model_date="2027-01-08")

    assert bench.session.promise.draft.promised_for == date(2027, 1, 1)


def test_when_the_caller_names_two_dates_the_models_date_is_used(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    propose(bench, "5000 on Friday or Saturday", model_date="2027-01-02")

    assert bench.session.promise.draft.promised_for == date(2027, 1, 2)


def test_when_the_caller_names_no_date_the_models_date_is_used(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    propose(bench, "five thousand rupees", model_date="2027-01-05")

    assert bench.session.promise.draft.promised_for == date(2027, 1, 5)


def test_a_date_the_caller_said_that_is_out_of_the_window_is_asked_again_with_the_latest_date(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = propose(bench, "5000 on the 29th", model_date="2027-01-05")

    assert outcome.say.startswith("I can only take a promise for a date up to 13 January 2027.")
    assert bench.session.state is CallState.T2_VERIFIED


@pytest.mark.parametrize(
    ("said", "accepted"),
    [("today", True), ("in 14 days", True), ("in 15 days", False), ("yesterday 29th", False)],
)
def test_the_window_runs_from_today_to_fourteen_days_ahead_for_spoken_dates(
    seeded_engine, said, accepted
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = propose(bench, f"5000 {said}", model_date="")

    assert isinstance(outcome.say, str)
    assert (bench.session.state is CallState.CONFIRMING_PROMISE) is accepted


# --- today is the IST date on the app clock ---


def bench_at(seeded_engine, moment: datetime, offset_minutes: int | None = None) -> OutboundBench:
    bench = OutboundBench(seeded_engine)
    bench.clock.now = moment
    clock = bench.clock if offset_minutes is None else shifted(bench.clock, offset_minutes)
    bench.environment = type(bench.environment)(
        **{**bench.environment.__dict__, "outbound": OutboundEnvironment(bench.link, clock)}
    )
    return bench


@pytest.mark.parametrize(
    ("moment", "today"),
    [
        (datetime(2026, 12, 30, 18, 29, 59, tzinfo=UTC), date(2026, 12, 30)),  # 23:59:59 IST
        (datetime(2026, 12, 30, 18, 30, 0, tzinfo=UTC), date(2026, 12, 31)),  # 00:00:00 IST
    ],
)
def test_the_promise_window_starts_on_the_ist_date_at_the_ist_midnight_edge(
    seeded_engine, moment, today
):
    bench = bench_at(seeded_engine, moment)
    bench.reach_passcode_step()

    bench.enter(bench.last_code())

    assert bench.session.promise.today == today


def test_the_demo_clock_offset_moves_the_start_of_the_promise_window(seeded_engine):
    bench = bench_at(seeded_engine, datetime(2026, 12, 30, 10, 0, tzinfo=UTC), 24 * 60)
    bench.reach_passcode_step()

    bench.enter(bench.last_code())

    assert bench.session.promise.today == date(2026, 12, 31)


def test_the_overdue_statement_is_still_spoken_at_the_midnight_edge(seeded_engine):
    bench = bench_at(seeded_engine, datetime(2026, 12, 30, 18, 30, 0, tzinfo=UTC))
    bench.reach_passcode_step()

    statement = bench.enter(bench.last_code())

    assert isinstance(statement, SpeakExact)
    assert statement.text.startswith("Our records show an overdue amount of")
