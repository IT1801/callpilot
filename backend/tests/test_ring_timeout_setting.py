"""A softphone rings for 30 seconds unless CALLPILOT_RING_TIMEOUT_SECONDS says otherwise."""

from callpilot.config import Settings


def test_the_softphone_rings_for_thirty_seconds_by_default():
    assert Settings.from_env({}).ring_timeout_seconds == 30


def test_a_blank_ring_timeout_falls_back_to_thirty_seconds():
    assert Settings.from_env({"CALLPILOT_RING_TIMEOUT_SECONDS": ""}).ring_timeout_seconds == 30


def test_the_ring_timeout_is_read_from_the_environment():
    assert Settings.from_env({"CALLPILOT_RING_TIMEOUT_SECONDS": "5"}).ring_timeout_seconds == 5
