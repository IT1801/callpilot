"""What the audit trail writes to the application log: outcomes and levels, never a passcode."""

from dataclasses import dataclass

import pytest
from loguru import logger

from callpilot.audit.trail import AuditTrail
from callpilot.banking.card_blocks import BlockedCard, CardBlockResult
from callpilot.banking.models import CardBlockReason, CardType
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action
from tests.card_support import FIRST_CODE, SECOND_CODE, CardBench
from tests.support import FakeClock


@dataclass
class LogLine:
    level: str
    message: str


@pytest.fixture
def log_lines() -> list[LogLine]:
    lines: list[LogLine] = []
    sink_id = logger.add(
        lambda message: lines.append(
            LogLine(message.record["level"].name, message.record["message"])
        ),
        level="DEBUG",
    )
    yield lines
    logger.remove(sink_id)


@pytest.fixture
def trail(seeded_engine) -> AuditTrail:
    return AuditTrail(seeded_engine, FakeClock())


def line_for(log_lines: list[LogLine], event: str) -> LogLine:
    [found] = [line for line in log_lines if f"event={event} " in line.message + " "]
    return found


def test_a_card_block_request_logs_its_reason(seeded_engine, log_lines):
    records = CardBlockRecords(
        AuditTrail(seeded_engine, FakeClock()), "call-1", lambda tier: None, lambda reason: None
    )

    records.card_block_requested(CardBlockReason.STOLEN)

    assert line_for(log_lines, "card_block.requested").message == (
        "event=card_block.requested call_id=call-1 reason=stolen"
    )


def test_a_blocked_card_logs_its_reason_and_reference_but_not_the_card_number(
    seeded_engine, log_lines
):
    records = CardBlockRecords(
        AuditTrail(seeded_engine, FakeClock()), "call-1", lambda tier: None, lambda reason: None
    )
    result = CardBlockResult("REF-ABCD2345", (BlockedCard(CardType.DEBIT, "6183"),))

    records.card_blocked("cust-diya", CardBlockReason.LOST, result)

    line = line_for(log_lines, "card.blocked")
    assert line.message == "event=card.blocked call_id=call-1 reason=lost reference=REF-ABCD2345"
    assert "6183" not in line.message


def test_a_failed_block_logs_its_cause(seeded_engine, log_lines):
    records = CardBlockRecords(
        AuditTrail(seeded_engine, FakeClock()), "call-1", lambda tier: None, lambda reason: None
    )

    records.card_block_failed("could_not_block")

    assert line_for(log_lines, "card_block.failed").message == (
        "event=card_block.failed call_id=call-1 cause=could_not_block"
    )


def test_a_failed_block_is_logged_as_a_warning(seeded_engine, log_lines):
    records = CardBlockRecords(
        AuditTrail(seeded_engine, FakeClock()), "call-1", lambda tier: None, lambda reason: None
    )

    records.card_block_failed("could_not_block")

    assert line_for(log_lines, "card_block.failed").level == "WARNING"


def test_a_wrong_passcode_is_logged_as_a_warning(trail, log_lines):
    trail.record("passcode.outcome", "call-1", result="wrong", send_number="1")

    assert line_for(log_lines, "passcode.outcome").level == "WARNING"


@pytest.mark.parametrize("result", ["passed", "expired", "sent"])
def test_any_other_passcode_outcome_is_logged_as_info(trail, log_lines, result):
    trail.record("passcode.outcome", "call-1", result=result, send_number="1")

    assert line_for(log_lines, "passcode.outcome").level == "INFO"


@pytest.mark.parametrize("kind", ["card_block.requested", "card.blocked", "verification.decision"])
def test_other_events_are_logged_as_info(trail, log_lines, kind):
    trail.record(kind, "call-1", reason="lost")

    assert line_for(log_lines, kind).level == "INFO"


def test_a_detail_that_is_not_an_outcome_is_not_logged(trail, log_lines):
    trail.record("card.blocked", "call-1", last_four="6183", customer_id="cust-diya")

    assert line_for(log_lines, "card.blocked").message == "event=card.blocked call_id=call-1"


def passcode_lines(log_lines: list[LogLine]) -> list[LogLine]:
    return [line for line in log_lines if "event=passcode.outcome " in line.message]


def test_the_wrong_code_outcome_reaches_the_log_as_a_warning_through_the_call_flow(
    seeded_engine, log_lines
):
    bench = CardBench(seeded_engine)
    bench.reach_passcode_step()

    bench.enter("000000")

    [line] = [line for line in passcode_lines(log_lines) if "result=wrong" in line.message]
    assert line.level == "WARNING"


def test_a_wrong_code_puts_no_passcode_digits_in_any_log_line(seeded_engine, log_lines):
    bench = CardBench(seeded_engine)
    bench.reach_passcode_step()

    bench.enter("000000")

    assert log_lines
    for line in log_lines:
        for digits in (FIRST_CODE, SECOND_CODE, "000000"):
            assert digits not in line.message


def test_a_right_code_and_a_block_put_no_passcode_digits_in_any_log_line(seeded_engine, log_lines):
    bench = CardBench(seeded_engine)
    bench.reach_confirmation()
    bench.session.handle_utterance("yes")
    bench.run_code_action(Action.BLOCK_CARD)

    assert bench.session.state is CallState.T2_VERIFIED
    assert any("event=card.blocked " in line.message for line in log_lines)
    for line in log_lines:
        for digits in (FIRST_CODE, SECOND_CODE):
            assert digits not in line.message
