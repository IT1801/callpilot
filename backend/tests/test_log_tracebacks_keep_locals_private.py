"""A logged exception shows where it happened, never the values held in the code around it."""

import pytest
from loguru import logger

from callpilot.app import configure_logging

CALLER_SECRET = "SECRET-date-of-birth-1988-04-12"


def fail_holding_a_secret() -> None:
    caller_secret = CALLER_SECRET
    raise ValueError(f"lookup failed ({len(caller_secret)} characters)")


def log_the_failure() -> None:
    try:
        fail_holding_a_secret()
    except ValueError:
        logger.exception("Could not look up the caller")


def a_frame_above_the_one_that_catches() -> None:
    log_the_failure()


@pytest.fixture
def logged(capsys):
    """Runs the action under the application's own logging set-up and returns what reached stderr."""

    def run(action) -> str:
        configure_logging()  # inside the test body: stderr is only the captured one from here on
        action()
        return capsys.readouterr().err

    return run


def test_a_logged_exception_shows_the_traceback_without_local_variable_values(logged):
    output = logged(log_the_failure)

    assert "ValueError: lookup failed" in output
    assert "fail_holding_a_secret" in output
    assert CALLER_SECRET not in output


def test_a_logged_exception_does_not_extend_the_traceback_above_where_it_was_caught(logged):
    output = logged(a_frame_above_the_one_that_catches)

    assert "fail_holding_a_secret" in output
    assert "a_frame_above_the_one_that_catches" not in output
