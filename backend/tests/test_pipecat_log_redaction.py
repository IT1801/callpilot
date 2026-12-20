"""Pipecat may quote what the caller said, so its log lines never carry it, while ours stay readable."""

import pytest
from loguru import logger

from callpilot.app import configure_logging
from callpilot.log_privacy import WITHHELD

SECRET = "SECRET-balance-Aarav-Mehta"


@pytest.fixture
def logged(capsys):
    """Logs through the application's own logging set-up and returns what reached stderr."""

    def log_as(module: str, message: str, level: str = "INFO") -> str:
        configure_logging()  # inside the test body: stderr is only the captured one from here on
        logger.patch(lambda record: record.update(name=module)).log(level, message)
        return capsys.readouterr().err

    return log_as


@pytest.mark.parametrize(
    "lead_in",
    [
        "Failed to parse function call arguments:",
        "Failed to parse function call arguments",
        "SarvamSTTService#0 received non-JSON text message:",
        "SarvamSTTService#0 received non-JSON text message",
        "SarvamSTTService#0: Transcription:",
        "SarvamSTTService#0: Transcription [",
        "SarvamTTSService#0: Generating TTS [",
        "OpenAILLMService#0: Calling function [",
        "OpenAILLMService#0 function call arguments for get_balance:",
        "OpenAILLMService#0 function call result for get_balance:",
    ],
)
def test_content_after_a_pipecat_lead_in_is_withheld(logged, lead_in):
    output = logged("pipecat.services.sarvam", f"{lead_in} {SECRET}")

    assert lead_in in output
    assert WITHHELD in output
    assert SECRET not in output


def test_content_that_spans_several_lines_is_withheld_whole(logged):
    output = logged("pipecat.services.llm", f"Transcription: first {SECRET}\nsecond {SECRET}")

    assert SECRET not in output
    assert "\nsecond" not in output


def test_lead_ins_are_recognised_whatever_their_letter_case(logged):
    output = logged("pipecat.services.llm", f"TRANSCRIPTION: {SECRET}")

    assert SECRET not in output


def test_date_of_birth_and_last_four_in_other_pipecat_messages_are_masked(logged):
    output = logged("pipecat.pipeline", "Session note: DOB 14 March 1990 and last four 4821")

    assert "14 March 1990" not in output
    assert "4821" not in output
    assert "Session note:" in output


def test_a_full_account_number_in_other_pipecat_messages_is_masked_to_its_last_four(logged):
    output = logged("pipecat.pipeline", "Looked up account 501200004821")

    assert "501200004821" not in output
    assert "XXXX 4821" in output


def test_a_pipecat_warning_without_personal_data_stays_readable(logged):
    output = logged("pipecat.transports", "Connection timed out after 30 seconds", level="WARNING")

    assert "Connection timed out after 30 seconds" in output
    assert WITHHELD not in output


def test_a_nested_pipecat_module_is_treated_as_pipecat(logged):
    output = logged("pipecat.services.sarvam.stt", f"Generating TTS [{SECRET}]")

    assert SECRET not in output


def test_a_lookalike_module_name_that_is_not_pipecat_is_left_alone(logged):
    output = logged("callpilot.voice.live_call", f"Transcription: {SECRET}")

    assert SECRET in output


def test_records_from_our_own_code_are_not_redacted_even_when_they_match_a_lead_in(logged):
    output = logged(
        "callpilot.voice.live_call", "Calling function [get_balance] with 14 March 1990"
    )

    assert "Calling function [get_balance] with 14 March 1990" in output


def test_our_own_timeout_warning_stays_readable(logged):
    output = logged("callpilot.conversation.silence", "Silence timeout after 8 seconds", "WARNING")

    assert "Silence timeout after 8 seconds" in output


def test_a_record_from_pipecat_is_still_written_not_dropped(logged):
    output = logged("pipecat.pipeline", "Pipeline started")

    assert "Pipeline started" in output
