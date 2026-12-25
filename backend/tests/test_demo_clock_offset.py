"""CALLPILOT_DEMO_CLOCK_OFFSET shifts the app clock by whole minutes, and is off unless set."""

from datetime import UTC, datetime, timedelta

import pytest

from callpilot.clock import shifted
from callpilot.config import Settings

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
ENV = {"CALLPILOT_PROVIDERS": "fake"}


def test_a_positive_offset_moves_the_clock_forward():
    assert shifted(lambda: NOW, 600)() == NOW + timedelta(hours=10)


def test_a_negative_offset_moves_the_clock_back():
    assert shifted(lambda: NOW, -90)() == NOW - timedelta(minutes=90)


def test_a_zero_offset_leaves_the_clock_alone():
    assert shifted(lambda: NOW, 0)() == NOW


def test_the_shifted_clock_keeps_following_the_clock_it_wraps():
    moments = iter([NOW, NOW + timedelta(minutes=5)])

    clock = shifted(lambda: next(moments), 60)

    assert [clock(), clock()] == [NOW + timedelta(hours=1), NOW + timedelta(hours=1, minutes=5)]


def test_the_offset_is_off_by_default():
    assert Settings.from_env(ENV).demo_clock_offset_minutes is None


@pytest.mark.parametrize("raw", ["", "   "])
def test_an_empty_offset_means_off(raw):
    assert (
        Settings.from_env({**ENV, "CALLPILOT_DEMO_CLOCK_OFFSET": raw}).demo_clock_offset_minutes
        is None
    )


@pytest.mark.parametrize(
    ("raw", "minutes"), [("600", 600), ("1440", 1440), ("-30", -30), (" 15 ", 15)]
)
def test_a_signed_whole_number_of_minutes_is_read(raw, minutes):
    settings = Settings.from_env({**ENV, "CALLPILOT_DEMO_CLOCK_OFFSET": raw})

    assert settings.demo_clock_offset_minutes == minutes


@pytest.mark.parametrize("raw", ["ten", "1.5", "10m", "1e3"])
def test_anything_else_stops_startup_with_a_clear_message(raw):
    with pytest.raises(ValueError, match="CALLPILOT_DEMO_CLOCK_OFFSET"):
        Settings.from_env({**ENV, "CALLPILOT_DEMO_CLOCK_OFFSET": raw})
