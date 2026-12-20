"""Repeated failed sign-ins are slowed down per email and per client address, and audited privately."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from callpilot.access.routes import SIGN_IN_FAILED_MESSAGE, SIGN_IN_THROTTLED_MESSAGE
from callpilot.access.throttle import SignInThrottle, email_fingerprint
from callpilot.audit.trail import AuditEvent
from tests.conftest import SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD
from tests.support import FakeClock, capture_logs

OTHER_EMAIL = "meera.iyer@novabank.example"
WRONG_PASSWORD = "not-the-password-hunter2"
LIMIT = 5
ADDRESS_LIMIT = 20
WINDOW_SECONDS = 15 * 60


def from_address(demo_app, address: str) -> TestClient:
    return TestClient(demo_app.client.app, client=(address, 50000))


def sign_in(client, email=SUPERVISOR_EMAIL, password=WRONG_PASSWORD):
    return client.post("/api/auth/sign-in", json={"email": email, "password": password})


def fail_times(client, count: int, email=SUPERVISOR_EMAIL) -> None:
    for _ in range(count):
        assert sign_in(client, email).status_code == 401


def audit_rows(demo_app, kind: str) -> list[AuditEvent]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == kind)))


# --- the throttled response ---


def test_a_throttled_response_is_distinct_from_the_wrong_password_response(demo_app):
    wrong = sign_in(demo_app.client)
    fail_times(demo_app.client, LIMIT - 1)

    throttled = sign_in(demo_app.client)

    assert wrong.status_code == 401
    assert wrong.json() == {"detail": SIGN_IN_FAILED_MESSAGE}
    assert throttled.status_code == 429
    assert throttled.json() == {"detail": SIGN_IN_THROTTLED_MESSAGE}
    assert SIGN_IN_THROTTLED_MESSAGE != SIGN_IN_FAILED_MESSAGE


def test_the_throttled_message_tells_the_wait_and_names_no_field():
    assert SIGN_IN_THROTTLED_MESSAGE == "Too many sign-in attempts. Try again in 15 minutes."
    assert "email" not in SIGN_IN_THROTTLED_MESSAGE.lower()
    assert "password" not in SIGN_IN_THROTTLED_MESSAGE.lower()


def test_retry_after_is_the_full_window_right_after_the_limit_is_hit(demo_app):
    fail_times(demo_app.client, LIMIT)

    response = sign_in(demo_app.client)

    assert response.headers["retry-after"] == str(WINDOW_SECONDS)


def test_retry_after_shrinks_as_time_passes_and_repeated_attempts_do_not_extend_it(demo_app):
    fail_times(demo_app.client, LIMIT)
    sign_in(demo_app.client)

    demo_app.clock.advance(seconds=100)
    after_100 = sign_in(demo_app.client, password=SUPERVISOR_PASSWORD)
    demo_app.clock.advance(seconds=200)
    after_300 = sign_in(demo_app.client)

    assert after_100.headers["retry-after"] == str(WINDOW_SECONDS - 100)
    assert after_300.headers["retry-after"] == str(WINDOW_SECONDS - 300)


def test_retry_after_counts_down_from_the_failure_that_ages_out_first(demo_app):
    fail_times(demo_app.client, LIMIT - 1)
    demo_app.clock.advance(seconds=60)
    fail_times(demo_app.client, 1)

    first = sign_in(demo_app.client)
    demo_app.clock.advance(seconds=60)
    second = sign_in(demo_app.client)

    assert first.headers["retry-after"] == str(WINDOW_SECONDS - 60)
    assert second.headers["retry-after"] == str(WINDOW_SECONDS - 120)


def test_retry_after_rounds_a_part_second_up_so_a_client_never_retries_early(demo_app):
    fail_times(demo_app.client, LIMIT)

    demo_app.clock.advance(seconds=0.5)

    assert sign_in(demo_app.client).headers["retry-after"] == str(WINDOW_SECONDS)


def test_retry_after_is_never_below_one_second_while_still_blocked(demo_app):
    fail_times(demo_app.client, LIMIT)

    demo_app.clock.advance(seconds=WINDOW_SECONDS - 0.2)

    response = sign_in(demo_app.client)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "1"


def test_retry_after_for_a_throttled_address_is_also_counted_down(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT):
        sign_in(attacker, f"guess{index}@novabank.example")
    demo_app.clock.advance(seconds=30)

    response = sign_in(attacker, OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 429
    assert response.headers["retry-after"] == str(WINDOW_SECONDS - 30)


def test_retry_after_is_the_longer_wait_when_both_the_email_and_the_address_are_blocked(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT):
        sign_in(attacker, f"guess{index}@novabank.example")
    demo_app.clock.advance(seconds=300)
    for index in range(LIMIT):
        fail_times(from_address(demo_app, f"10.0.6.{index}"), 1)

    response = sign_in(attacker)

    assert response.headers["retry-after"] == str(WINDOW_SECONDS)


def test_a_signed_in_response_carries_no_retry_after(demo_app):
    response = sign_in(demo_app.client, password=SUPERVISOR_PASSWORD)

    assert response.status_code == 200
    assert "retry-after" not in response.headers


# --- per email ---


def test_the_sixth_failed_attempt_for_an_email_is_throttled_with_the_generic_message(demo_app):
    fail_times(demo_app.client, LIMIT)

    response = sign_in(demo_app.client)

    assert response.status_code == 429
    assert response.json() == {"detail": SIGN_IN_THROTTLED_MESSAGE}


def test_four_failures_do_not_throttle_the_correct_password(demo_app):
    fail_times(demo_app.client, LIMIT - 1)

    response = sign_in(demo_app.client, password=SUPERVISOR_PASSWORD)

    assert response.status_code == 200


def test_a_throttled_email_is_refused_even_with_the_correct_password(demo_app):
    fail_times(demo_app.client, LIMIT)

    response = sign_in(demo_app.client, password=SUPERVISOR_PASSWORD)

    assert response.status_code == 429
    assert "set-cookie" not in response.headers


def test_failures_for_one_email_do_not_throttle_another_email_from_another_address(demo_app):
    fail_times(from_address(demo_app, "10.0.0.1"), LIMIT)

    response = sign_in(from_address(demo_app, "10.0.0.2"), OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 200


def test_five_failures_for_one_email_from_a_shared_address_do_not_block_another_email_there(
    demo_app,
):
    shared = from_address(demo_app, "192.0.2.50")
    fail_times(shared, LIMIT)
    assert sign_in(shared).status_code == 429

    response = sign_in(shared, OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 200


def test_failures_from_many_addresses_still_throttle_the_one_email(demo_app):
    for index in range(LIMIT):
        fail_times(from_address(demo_app, f"10.0.1.{index}"), 1)

    response = sign_in(from_address(demo_app, "10.0.1.99"), password=SUPERVISOR_PASSWORD)

    assert response.status_code == 429


def test_the_same_email_in_other_letter_case_and_spacing_counts_as_one(demo_app):
    variants = [SUPERVISOR_EMAIL.upper(), f"  {SUPERVISOR_EMAIL} ", SUPERVISOR_EMAIL] * 2
    for index, email in enumerate(variants[:LIMIT]):
        assert sign_in(from_address(demo_app, f"10.0.2.{index}"), email).status_code == 401

    assert sign_in(from_address(demo_app, "10.0.2.99")).status_code == 429


def test_an_unknown_email_is_throttled_too_so_that_it_cannot_be_told_from_a_known_one(demo_app):
    fail_times(demo_app.client, LIMIT, email="nobody@novabank.example")

    response = sign_in(demo_app.client, "nobody@novabank.example")

    assert response.status_code == 429
    assert response.json() == {"detail": SIGN_IN_THROTTLED_MESSAGE}


# --- per client address ---


def test_one_address_trying_many_emails_is_throttled_at_the_address_limit(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT):
        assert sign_in(attacker, f"guess{index}@novabank.example").status_code == 401

    response = sign_in(attacker, OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 429
    assert response.json() == {"detail": SIGN_IN_THROTTLED_MESSAGE}


def test_nineteen_failures_from_one_address_do_not_block_it(demo_app):
    client = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT - 1):
        assert sign_in(client, f"guess{index}@novabank.example").status_code == 401

    response = sign_in(client, OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 200


def test_the_twentieth_failure_from_an_address_blocks_the_twenty_first_attempt(demo_app):
    client = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT):
        assert sign_in(client, f"guess{index}@novabank.example").status_code == 401

    twenty_first = sign_in(client, "guess-last@novabank.example")

    assert twenty_first.status_code == 429


def test_a_throttled_address_does_not_block_other_addresses(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    for index in range(ADDRESS_LIMIT):
        assert sign_in(attacker, f"guess{index}@novabank.example").status_code == 401

    response = sign_in(from_address(demo_app, "198.51.100.2"), OTHER_EMAIL, SUPERVISOR_PASSWORD)

    assert response.status_code == 200


# --- the window ---


def test_a_throttled_email_is_still_blocked_just_inside_the_window(demo_app):
    fail_times(demo_app.client, LIMIT)

    demo_app.clock.advance(minutes=14, seconds=59)

    assert sign_in(demo_app.client, password=SUPERVISOR_PASSWORD).status_code == 429


def test_a_throttled_email_can_sign_in_once_fifteen_minutes_have_passed(demo_app):
    fail_times(demo_app.client, LIMIT)

    demo_app.clock.advance(minutes=15)

    assert sign_in(demo_app.client, password=SUPERVISOR_PASSWORD).status_code == 200


def test_failures_older_than_the_window_do_not_count_towards_the_limit(demo_app):
    fail_times(demo_app.client, LIMIT - 1)
    demo_app.clock.advance(minutes=16)

    fail_times(demo_app.client, LIMIT - 1)

    assert sign_in(demo_app.client, password=SUPERVISOR_PASSWORD).status_code == 200


def fail_three_then_two_ten_minutes_later_then_wait_six_more(demo_app) -> None:
    fail_times(demo_app.client, 3)
    demo_app.clock.advance(minutes=10)
    fail_times(demo_app.client, 2)
    demo_app.clock.advance(minutes=6)  # the first three are now 16 minutes old, the last two 6


def test_failures_that_have_aged_out_stop_counting_while_newer_ones_remain(demo_app):
    fail_three_then_two_ten_minutes_later_then_wait_six_more(demo_app)

    fail_times(demo_app.client, LIMIT - 2 - 1)

    assert sign_in(demo_app.client, password=SUPERVISOR_PASSWORD).status_code == 200


def test_failures_inside_the_window_still_count_after_older_ones_aged_out(demo_app):
    fail_three_then_two_ten_minutes_later_then_wait_six_more(demo_app)

    fail_times(demo_app.client, LIMIT - 2)

    assert sign_in(demo_app.client, password=SUPERVISOR_PASSWORD).status_code == 429


# --- a success resets only that email ---


def test_a_successful_sign_in_clears_that_emails_earlier_failures(demo_app):
    fail_times(from_address(demo_app, "10.0.3.1"), LIMIT - 1)
    assert (
        sign_in(from_address(demo_app, "10.0.3.2"), password=SUPERVISOR_PASSWORD).status_code == 200
    )

    for index in range(LIMIT - 1):
        fail_times(from_address(demo_app, f"10.0.3.{10 + index}"), 1)

    response = sign_in(from_address(demo_app, "10.0.3.99"), password=SUPERVISOR_PASSWORD)
    assert response.status_code == 200


def test_a_successful_sign_in_does_not_clear_another_emails_failures(demo_app):
    fail_times(from_address(demo_app, "10.0.4.1"), LIMIT - 1, email=OTHER_EMAIL)
    assert (
        sign_in(from_address(demo_app, "10.0.4.2"), password=SUPERVISOR_PASSWORD).status_code == 200
    )

    fail_times(from_address(demo_app, "10.0.4.3"), 1, email=OTHER_EMAIL)

    response = sign_in(from_address(demo_app, "10.0.4.4"), OTHER_EMAIL, SUPERVISOR_PASSWORD)
    assert response.status_code == 429


def test_a_success_does_not_clear_the_failures_counted_against_the_address():
    clock = FakeClock()
    throttle = SignInThrottle(clock)
    for _ in range(ADDRESS_LIMIT - 1):
        throttle.record_failure(SUPERVISOR_EMAIL, "203.0.113.7")

    throttle.reset_email(SUPERVISOR_EMAIL)
    throttle.record_failure(OTHER_EMAIL, "203.0.113.7")

    assert throttle.is_blocked("someone-else@novabank.example", "203.0.113.7")


def test_resetting_one_email_leaves_a_blocked_other_email_blocked():
    throttle = SignInThrottle(FakeClock())
    for index in range(LIMIT):
        throttle.record_failure(OTHER_EMAIL, f"10.0.5.{index}")

    throttle.reset_email(SUPERVISOR_EMAIL)

    assert throttle.is_blocked(OTHER_EMAIL, "10.0.5.99")


def test_the_throttle_window_is_measured_on_the_injected_clock():
    clock = FakeClock()
    throttle = SignInThrottle(clock, max_email_failures=2, window=timedelta(minutes=1))
    throttle.record_failure(SUPERVISOR_EMAIL, "a")
    throttle.record_failure(SUPERVISOR_EMAIL, "b")
    assert throttle.is_blocked(SUPERVISOR_EMAIL, "c")

    clock.advance(minutes=1)

    assert not throttle.is_blocked(SUPERVISOR_EMAIL, "c")


def test_the_wait_is_until_enough_old_failures_age_out_when_concurrent_attempts_overshot_the_limit():
    clock = FakeClock()
    throttle = SignInThrottle(clock)
    for _ in range(LIMIT + 2):  # two attempts raced past the check before either was counted
        throttle.record_failure(SUPERVISOR_EMAIL, "203.0.113.7")
        clock.advance(seconds=10)

    wait = throttle.retry_after_seconds(SUPERVISOR_EMAIL, "198.51.100.2")

    # the 3 oldest (at 0s, 10s, 20s) must age out before only 4 remain; now is 70s
    assert wait == WINDOW_SECONDS + 20 - 70


# --- audit ---


def test_a_failed_sign_in_is_audited_with_a_short_fingerprint_and_the_client_address(demo_app):
    from_one = from_address(demo_app, "203.0.113.7")

    sign_in(from_one, SUPERVISOR_EMAIL)

    [event] = audit_rows(demo_app, "access.sign_in_failed")
    assert event.call_id is None
    assert event.details == {
        "email_fingerprint": email_fingerprint(SUPERVISOR_EMAIL),
        "client": "203.0.113.7",
    }
    assert len(event.details["email_fingerprint"]) == 12


def test_a_throttled_sign_in_is_audited_with_the_same_fields(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    fail_times(attacker, LIMIT)

    sign_in(attacker)

    [event] = audit_rows(demo_app, "access.sign_in_throttled")
    assert event.details == {
        "email_fingerprint": email_fingerprint(SUPERVISOR_EMAIL),
        "client": "203.0.113.7",
    }


def test_the_fingerprint_is_the_same_whatever_the_case_or_spacing_of_the_email(demo_app):
    sign_in(demo_app.client, f"  {SUPERVISOR_EMAIL.upper()} ")

    [event] = audit_rows(demo_app, "access.sign_in_failed")
    assert event.details["email_fingerprint"] == email_fingerprint(SUPERVISOR_EMAIL)


def test_different_emails_have_different_fingerprints(demo_app):
    sign_in(demo_app.client, SUPERVISOR_EMAIL)
    sign_in(demo_app.client, OTHER_EMAIL)

    fingerprints = {
        row.details["email_fingerprint"] for row in audit_rows(demo_app, "access.sign_in_failed")
    }
    assert len(fingerprints) == 2


def test_neither_the_email_nor_the_password_is_stored_in_any_audit_row(demo_app):
    attacker = from_address(demo_app, "203.0.113.7")
    fail_times(attacker, LIMIT)
    sign_in(attacker)

    with Session(demo_app.engine) as db:
        everything = " ".join(
            str(row.details) + str(row.kind) for row in db.exec(select(AuditEvent))
        )
    assert SUPERVISOR_EMAIL not in everything
    assert "priya" not in everything.lower()
    assert WRONG_PASSWORD not in everything


def test_neither_the_email_nor_the_password_is_logged(demo_app):
    logged = capture_logs()
    attacker = from_address(demo_app, "203.0.113.7")
    fail_times(attacker, LIMIT)
    sign_in(attacker)

    everything = " ".join(logged)
    assert "access.sign_in_failed" in everything
    assert SUPERVISOR_EMAIL not in everything
    assert "priya" not in everything.lower()
    assert WRONG_PASSWORD not in everything


def test_a_successful_sign_in_is_not_audited_as_a_failure(demo_app):
    demo_app.sign_in()

    assert audit_rows(demo_app, "access.sign_in_failed") == []
    assert audit_rows(demo_app, "access.sign_in_throttled") == []
