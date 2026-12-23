"""The Card security page's "Failed verification attempts" tab, read from the audit trail."""

import pytest
from sqlmodel import Session

from callpilot.banking.models import CardBlockReason
from callpilot.dashboard.card_security_queries import list_failed_verifications
from callpilot.dashboard.schemas import CallType, FailedStep
from tests.card_security_support import AuditWriter, add_call


def attempts(engine):
    with Session(engine) as db:
        return list_failed_verifications(db)


@pytest.fixture
def audit(seeded_engine) -> AuditWriter:
    add_call(seeded_engine, "call-1", "cust-diya")
    return AuditWriter(seeded_engine)


def steps(engine) -> list[FailedStep]:
    return [row.failed_step for row in attempts(engine)]


def test_a_fresh_database_has_no_failed_attempts(seeded_engine):
    assert attempts(seeded_engine) == []


# --- which events count ---


def test_a_failed_date_of_birth_and_digits_check_is_listed_with_that_step(seeded_engine, audit):
    audit.verification_result("call-1", "failed")

    assert steps(seeded_engine) == [FailedStep.DATE_OF_BIRTH_AND_DIGITS]
    assert FailedStep.DATE_OF_BIRTH_AND_DIGITS.value == "Date of birth and digits"


def test_a_passed_date_of_birth_and_digits_check_is_not_listed(seeded_engine, audit):
    audit.verification_result("call-1", "passed")

    assert attempts(seeded_engine) == []


def test_a_wrong_passcode_is_listed_as_passcode_wrong(seeded_engine, audit):
    audit.passcode_outcome("call-1", "wrong", ends_verification=True)

    assert steps(seeded_engine) == [FailedStep.PASSCODE_WRONG]
    assert FailedStep.PASSCODE_WRONG.value == "Passcode wrong"


def test_an_expired_passcode_that_ended_the_verification_is_listed_as_passcode_expired(
    seeded_engine, audit
):
    audit.passcode_outcome("call-1", "expired", ends_verification=True)

    assert steps(seeded_engine) == [FailedStep.PASSCODE_EXPIRED]
    assert FailedStep.PASSCODE_EXPIRED.value == "Passcode expired"


def test_an_expired_passcode_with_a_resend_left_is_not_listed(seeded_engine, audit):
    audit.passcode_outcome("call-1", "expired", ends_verification=False)

    assert attempts(seeded_engine) == []


def test_a_resend_that_then_expires_for_good_is_listed_once(seeded_engine, audit):
    audit.passcode_outcome("call-1", "expired", ends_verification=False, send_number=1)
    audit.passcode_outcome("call-1", "expired", ends_verification=True, send_number=2)

    assert steps(seeded_engine) == [FailedStep.PASSCODE_EXPIRED]


def test_a_passed_passcode_is_not_listed(seeded_engine, audit):
    audit.passcode_outcome("call-1", "passed")

    assert attempts(seeded_engine) == []


def test_a_passcode_that_was_only_sent_is_not_listed(seeded_engine, audit):
    audit.passcode_outcome("call-1", "sent")

    assert attempts(seeded_engine) == []


def test_other_audit_events_on_the_call_are_not_listed(seeded_engine, audit):
    audit.write("card_block.requested", "call-1", reason="lost")
    audit.write("card_block.failed", "call-1", cause="database")
    audit.write("consent.recorded", "call-1", result="agreed")

    assert attempts(seeded_engine) == []


# --- the row ---


def test_the_row_carries_the_call_the_customer_name_and_the_event_time_in_ist(seeded_engine, audit):
    audit.verification_result("call-1", "failed")

    [row] = attempts(seeded_engine)

    assert (row.call_id, row.customer_name, row.at_ist) == (
        "call-1",
        "Diya Kapoor",
        "2026-03-02T15:31:00+05:30",
    )


def test_attempts_are_listed_newest_first(seeded_engine, audit):
    audit.verification_result("call-1", "failed")
    audit.passcode_outcome("call-1", "wrong", ends_verification=True)
    audit.passcode_outcome("call-1", "expired", ends_verification=True)

    assert steps(seeded_engine) == [
        FailedStep.PASSCODE_EXPIRED,
        FailedStep.PASSCODE_WRONG,
        FailedStep.DATE_OF_BIRTH_AND_DIGITS,
    ]


def test_attempts_from_different_calls_are_interleaved_by_time_newest_first(seeded_engine, audit):
    add_call(seeded_engine, "call-2", "cust-aarav")
    audit.verification_result("call-1", "failed")
    audit.verification_result("call-2", "failed")
    audit.passcode_outcome("call-1", "wrong", ends_verification=True)

    assert [(r.call_id, r.customer_name) for r in attempts(seeded_engine)] == [
        ("call-1", "Diya Kapoor"),
        ("call-2", "Aarav Mehta"),
        ("call-1", "Diya Kapoor"),
    ]


# --- call type ---


def test_a_call_with_no_card_block_request_is_an_account_query(seeded_engine, audit):
    audit.verification_result("call-1", "failed")

    assert [r.call_type for r in attempts(seeded_engine)] == [CallType.ACCOUNT_QUERY]
    assert CallType.ACCOUNT_QUERY.value == "Account query"


@pytest.mark.parametrize("reason", list(CardBlockReason))
def test_a_call_that_asked_to_block_a_card_is_a_card_block_call(seeded_engine, reason):
    add_call(seeded_engine, "call-block", "cust-diya", card_block_intent=reason)
    AuditWriter(seeded_engine).verification_result("call-block", "failed")

    assert [r.call_type for r in attempts(seeded_engine)] == [CallType.CARD_BLOCK]
    assert CallType.CARD_BLOCK.value == "Card block"


def test_the_call_type_is_decided_per_call(seeded_engine, audit):
    add_call(seeded_engine, "call-block", "cust-aarav", card_block_intent=CardBlockReason.STOLEN)
    audit.verification_result("call-1", "failed")
    audit.verification_result("call-block", "failed")

    assert [(r.call_id, r.call_type) for r in attempts(seeded_engine)] == [
        ("call-block", CallType.CARD_BLOCK),
        ("call-1", CallType.ACCOUNT_QUERY),
    ]
