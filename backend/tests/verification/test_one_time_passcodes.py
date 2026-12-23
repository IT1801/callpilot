"""Sending and checking one-time passcodes, with an injected clock."""

import hmac
from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from callpilot.verification import passcode
from callpilot.verification.models import PasscodeRecord, PasscodeStatus
from callpilot.verification.passcode import PasscodeOutcome, PasscodeService, random_code
from tests.card_support import FIRST_CODE, SECOND_CODE, code_in
from tests.support import START_OF_DAY_UTC, FakeClock

CALL = "call-1"


class Bench:
    def __init__(self, engine, codes=(FIRST_CODE, SECOND_CODE)):
        self.engine = engine
        self.clock = FakeClock()
        self.texts: list[tuple[str, str, str]] = []
        remaining = iter(codes)
        self.service = PasscodeService(
            engine,
            self.clock,
            lambda customer, phone, body: self.texts.append((customer, phone, body)),
            key=b"k" * 32,
            new_code=lambda: next(remaining),
        )

    def records(self) -> list[PasscodeRecord]:
        with Session(self.engine) as db:
            return list(db.exec(select(PasscodeRecord).order_by(PasscodeRecord.id)))


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


# --- the code and the text ---


def test_the_code_goes_to_the_customers_registered_phone_in_the_text(bench):
    bench.service.issue(CALL, "cust-diya")

    [(customer, phone, body)] = bench.texts
    assert (customer, phone) == ("cust-diya", "+91 91234 55678")
    assert code_in(body) == FIRST_CODE


def test_the_text_says_the_code_is_valid_for_five_minutes(bench):
    bench.service.issue(CALL, "cust-diya")

    assert "5 minutes" in bench.texts[0][2]


def test_a_random_code_is_six_digits_and_keeps_leading_zeros(monkeypatch):
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: 42)

    assert random_code() == "000042"


def test_random_codes_are_always_six_digits():
    assert all(len(random_code()) == 6 and random_code().isdigit() for _ in range(200))


def test_issuing_reports_the_send_number_and_an_expiry_five_minutes_ahead(bench):
    issued = bench.service.issue(CALL, "cust-diya")

    assert issued.send_number == 1
    assert issued.expires_at == START_OF_DAY_UTC + timedelta(minutes=5)


# --- what is stored ---


def test_the_stored_record_does_not_hold_the_code(bench):
    bench.service.issue(CALL, "cust-diya")

    [record] = bench.records()
    assert FIRST_CODE not in record.code_mac
    assert FIRST_CODE not in " ".join(str(value) for value in record.model_dump().values())


def test_the_stored_value_is_not_a_plain_hash_of_the_code(bench):
    import hashlib

    bench.service.issue(CALL, "cust-diya")

    [record] = bench.records()
    plain_hashes = {
        hashlib.sha256(FIRST_CODE.encode()).hexdigest(),
        hashlib.sha256(f"{CALL}:{FIRST_CODE}".encode()).hexdigest(),
    }
    assert record.code_mac not in plain_hashes


def test_two_services_with_different_keys_store_different_values_for_the_same_code(seeded_engine):
    first, second = Bench(seeded_engine), Bench(seeded_engine)
    second.service = PasscodeService(
        seeded_engine, second.clock, lambda *_: None, key=b"z" * 32, new_code=lambda: FIRST_CODE
    )

    first.service.issue("call-a", "cust-diya")
    second.service.issue("call-b", "cust-diya")

    macs = [record.code_mac for record in first.records()]
    assert len(set(macs)) == 2


# --- checking ---


def test_the_right_code_passes(bench):
    bench.service.issue(CALL, "cust-diya")

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.PASSED


def test_a_wrong_code_is_wrong(bench):
    bench.service.issue(CALL, "cust-diya")

    assert bench.service.verify(CALL, "000000") is PasscodeOutcome.WRONG


def test_a_code_issued_for_another_call_does_not_pass(bench):
    bench.service.issue("call-a", "cust-diya")

    assert bench.service.verify("call-b", FIRST_CODE) is PasscodeOutcome.NO_CODE


def test_checking_when_no_code_was_sent_finds_no_code(bench):
    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.NO_CODE


def test_a_code_works_one_second_before_five_minutes(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=4, seconds=59)

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.PASSED


def test_a_code_is_expired_at_exactly_five_minutes(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=5)

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.EXPIRED


def test_an_expired_code_is_expired_even_when_the_digits_are_wrong(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=6)

    assert bench.service.verify(CALL, "000000") is PasscodeOutcome.EXPIRED


def test_an_expired_check_marks_the_record_expired(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=5)

    bench.service.verify(CALL, FIRST_CODE)

    assert [record.status for record in bench.records()] == [PasscodeStatus.EXPIRED]


def test_a_code_works_only_once(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.service.verify(CALL, FIRST_CODE)

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.NO_CODE


def test_a_passed_code_is_recorded_as_passed(bench):
    bench.service.issue(CALL, "cust-diya")

    bench.service.verify(CALL, FIRST_CODE)

    assert [record.status for record in bench.records()] == [PasscodeStatus.PASSED]


def test_after_a_wrong_entry_the_right_code_no_longer_works(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.service.verify(CALL, "000000")

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.NO_CODE


def test_a_code_already_used_by_a_racing_check_does_not_pass_a_second_time(bench, monkeypatch):
    bench.service.issue(CALL, "cust-diya")
    stale_pending_copy = bench.records()[0].model_copy()
    bench.service.verify(CALL, FIRST_CODE)
    monkeypatch.setattr(passcode, "_latest", lambda db, call_id: stale_pending_copy)

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.NO_CODE


def test_the_old_code_is_wrong_once_a_new_code_has_been_sent(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.service.issue(CALL, "cust-diya")

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.WRONG


def test_the_new_code_passes_after_a_second_send(bench):
    bench.service.issue(CALL, "cust-diya")
    second = bench.service.issue(CALL, "cust-diya")

    assert second.send_number == 2
    assert bench.service.verify(CALL, SECOND_CODE) is PasscodeOutcome.PASSED


def test_the_codes_are_compared_in_constant_time(bench, monkeypatch):
    bench.service.issue(CALL, "cust-diya")
    compared: list[tuple] = []
    real = hmac.compare_digest

    def spy(left, right):
        compared.append((left, right))
        return real(left, right)

    monkeypatch.setattr(passcode.hmac, "compare_digest", spy)

    bench.service.verify(CALL, FIRST_CODE)

    assert len(compared) == 1


# --- expiry by the watch ---


def test_a_code_is_not_expired_by_the_watch_before_five_minutes(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=4, seconds=59)

    assert bench.service.expire_if_due(CALL) is False


def test_the_watch_expires_a_code_at_five_minutes(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=5)

    assert bench.service.expire_if_due(CALL) is True
    assert [record.status for record in bench.records()] == [PasscodeStatus.EXPIRED]


def test_the_watch_expires_a_code_only_once(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=5)
    bench.service.expire_if_due(CALL)

    assert bench.service.expire_if_due(CALL) is False


def test_the_watch_does_not_expire_a_code_that_already_passed(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.service.verify(CALL, FIRST_CODE)
    bench.clock.advance(minutes=10)

    assert bench.service.expire_if_due(CALL) is False
    assert [record.status for record in bench.records()] == [PasscodeStatus.PASSED]


def test_a_code_expired_by_the_watch_cannot_then_be_used(bench):
    bench.service.issue(CALL, "cust-diya")
    bench.clock.advance(minutes=5)
    bench.service.expire_if_due(CALL)

    assert bench.service.verify(CALL, FIRST_CODE) is PasscodeOutcome.EXPIRED


def test_the_watch_has_nothing_to_expire_when_no_code_was_sent(bench):
    assert bench.service.expire_if_due(CALL) is False


def test_two_codes_cannot_be_stored_with_the_same_send_number_for_one_call(bench):
    bench.service.issue(CALL, "cust-diya")
    sent_at = START_OF_DAY_UTC

    with Session(bench.engine) as db:
        db.add(
            PasscodeRecord(
                call_id=CALL,
                customer_id="cust-diya",
                send_number=1,
                code_mac="another-mac",
                sent_at=sent_at,
                expires_at=sent_at + timedelta(minutes=5),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()


def test_the_same_send_number_is_allowed_on_a_different_call(bench):
    bench.service.issue(CALL, "cust-diya")

    bench.service.issue("call-2", "cust-diya")

    assert sorted((record.call_id, record.send_number) for record in bench.records()) == [
        ("call-1", 1),
        ("call-2", 1),
    ]
