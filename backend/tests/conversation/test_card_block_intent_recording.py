"""A card-block request is reported to the call record, so the Card security page can tell call types."""

from dataclasses import replace

import pytest

from callpilot.banking.models import CardBlockReason
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.tool_types import CardBlockEnvironment
from tests.card_support import CardBench, audit_events


class IntentLog:
    """Stands in for the call recorder; notes the audit trail at the moment of each report."""

    def __init__(self, engine):
        self.reasons: list[CardBlockReason] = []
        self.requests_audited_at_report: list[int] = []
        self._engine = engine

    def __call__(self, reason: CardBlockReason) -> None:
        self.reasons.append(reason)
        self.requests_audited_at_report.append(
            len(audit_events(self._engine, "card_block.requested"))
        )


@pytest.fixture
def bench(seeded_engine) -> tuple[CardBench, IntentLog]:
    bench = CardBench(seeded_engine, "cust-diya")
    log = IntentLog(seeded_engine)
    records = CardBlockRecords(bench.audit, "call-1", bench.tiers.append, log)
    card_block = replace(bench.environment.card_block, records=records)
    bench.environment = replace(bench.environment, card_block=card_block)
    return bench, log


@pytest.mark.parametrize("reason", list(CardBlockReason))
def test_asking_to_block_a_card_reports_the_reason(bench, reason):
    bench, log = bench

    bench.ask_to_block(reason.value)

    assert log.reasons == [reason]


def test_the_reason_is_reported_after_the_card_block_requested_event_is_audited(bench):
    bench, log = bench

    bench.ask_to_block("stolen")

    assert log.requests_audited_at_report == [1]


def test_a_request_with_no_usable_reason_reports_nothing(bench):
    bench, log = bench

    bench.ask_to_block("somebody borrowed it")

    assert log.reasons == []


def test_account_questions_report_no_card_block_intent(bench):
    bench, log = bench
    bench.verify()

    bench.run("get_balance")
    bench.run("get_recent_transactions")
    bench.run("get_next_emi")

    assert log.reasons == []


def test_a_card_block_request_is_still_reported_when_the_caller_fails_verification(bench):
    bench, log = bench
    bench.ask_to_block("lost")

    bench.verify(last_four="0000")

    assert log.reasons == [CardBlockReason.LOST]


def test_card_block_records_cannot_be_built_without_the_intent_callback(seeded_engine):
    bench = CardBench(seeded_engine)

    with pytest.raises(TypeError):
        CardBlockRecords(bench.audit, "call-1", bench.tiers.append)


def test_the_card_block_environment_cannot_be_built_without_a_way_to_send_texts(seeded_engine):
    environment = CardBench(seeded_engine).environment.card_block

    with pytest.raises(TypeError):
        CardBlockEnvironment(environment.passcodes, environment.records, environment.clock)
