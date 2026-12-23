"""CALLPILOT_DEV_OUTBOX: on unless explicitly turned off."""

import pytest

from callpilot.config import Settings


def test_the_dev_outbox_is_on_by_default():
    assert Settings.from_env({}).dev_outbox_enabled is True


@pytest.mark.parametrize("value", ["", "  "])
def test_a_blank_value_keeps_it_on(value):
    assert Settings.from_env({"CALLPILOT_DEV_OUTBOX": value}).dev_outbox_enabled is True


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "on", "yes"])
def test_true_like_values_turn_it_on(value):
    assert Settings.from_env({"CALLPILOT_DEV_OUTBOX": value}).dev_outbox_enabled is True


@pytest.mark.parametrize("value", ["false", "False", "0", "off", "no"])
def test_false_like_values_turn_it_off(value):
    assert Settings.from_env({"CALLPILOT_DEV_OUTBOX": value}).dev_outbox_enabled is False


def test_it_is_independent_of_the_provider_mode():
    settings = Settings.from_env({"CALLPILOT_PROVIDERS": "real"})

    assert settings.dev_outbox_enabled is True


def test_a_value_that_is_not_a_flag_is_refused_with_a_clear_message():
    with pytest.raises(ValueError, match="CALLPILOT_DEV_OUTBOX must be 'true' or 'false'"):
        Settings.from_env({"CALLPILOT_DEV_OUTBOX": "maybe"})
