import re

import pytest

from callpilot.consent.script import AFTER_AGREEMENT, AFTER_REFUSAL, CONSENT_WORDING
from tests.support import demo_call, wait_until

ACCOUNT_NUMBER_AARAV = "501200004821"


def run_call(demo_app, customer_id, utterances, expected_lines):
    with demo_call(demo_app, customer_id) as call:
        for utterance in utterances:
            call.say(utterance)
        call.wait_for_transcript(expected_lines)
        lines = list(call.transcript)
    wait_until(lambda: _all_ended(demo_app), "calls to finish")
    return lines


def _all_ended(demo_app) -> bool:
    calls = demo_app.client.get("/api/calls").json()
    return bool(calls) and all(call["endedAt"] for call in calls)


@pytest.fixture
def signed_in(demo_app):
    demo_app.sign_in()
    return demo_app


def list_calls(demo_app) -> list[dict]:
    return demo_app.client.get("/api/calls").json()


def test_call_list_is_empty_before_any_call(signed_in):
    assert list_calls(signed_in) == []


def test_completed_call_is_listed_with_customer_masked_account_and_status(signed_in):
    run_call(signed_in, "cust-aarav", ["yes"], 3)

    [call] = list_calls(signed_in)

    assert (call["customerName"], call["maskedAccount"], call["status"]) == (
        "Aarav Mehta",
        "XXXX 4821",
        "Completed",
    )


def test_call_list_exposes_start_and_end_times_so_duration_can_be_shown(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        signed_in.clock.advance(minutes=2, seconds=14)
    wait_until(lambda: _all_ended(signed_in), "call to finish")

    [row] = list_calls(signed_in)

    assert (row["startedAt"], row["endedAt"]) == ("2026-03-02T10:00:00Z", "2026-03-02T10:02:14Z")


def test_refused_call_is_listed_as_consent_refused(signed_in):
    run_call(signed_in, "cust-diya", ["no"], 3)

    assert list_calls(signed_in)[0]["status"] == "Consent refused"


def test_call_left_before_answering_is_listed_as_abandoned(signed_in):
    with demo_call(signed_in):
        pass
    wait_until(lambda: _all_ended(signed_in), "call to finish")

    assert list_calls(signed_in)[0]["status"] == "Abandoned"


def test_call_still_in_progress_is_listed_as_live_without_an_end_time(signed_in):
    with demo_call(signed_in):
        [row] = list_calls(signed_in)

        assert (row["status"], row["endedAt"]) == ("LIVE", None)


def test_newest_call_is_listed_first(signed_in):
    run_call(signed_in, "cust-aarav", ["yes"], 3)
    signed_in.clock.advance(minutes=10)
    run_call(signed_in, "cust-diya", ["yes"], 3)

    assert [row["customerName"] for row in list_calls(signed_in)] == ["Diya Kapoor", "Aarav Mehta"]


def test_every_call_is_listed_with_its_own_customer_account(signed_in):
    run_call(signed_in, "cust-aarav", ["no"], 3)
    run_call(signed_in, "cust-ishita", ["no"], 3)

    accounts = {row["customerName"]: row["maskedAccount"] for row in list_calls(signed_in)}

    assert accounts == {"Aarav Mehta": "XXXX 4821", "Ishita Banerjee": "XXXX 9918"}


def test_call_summary_uses_camel_case_keys(signed_in):
    run_call(signed_in, "cust-aarav", ["yes"], 3)

    assert set(list_calls(signed_in)[0]) == {
        "id",
        "customerName",
        "maskedAccount",
        "startedAt",
        "endedAt",
        "status",
        "tier",
        "consent",
    }


def test_new_call_starts_at_tier_t0(signed_in):
    run_call(signed_in, "cust-aarav", ["yes"], 3)

    assert list_calls(signed_in)[0]["tier"] == "T0"


def test_opening_a_call_shows_the_full_transcript_in_order_with_speakers(signed_in):
    run_call(signed_in, "cust-aarav", ["yes"], 3)
    call_id = list_calls(signed_in)[0]["id"]

    turns = signed_in.client.get(f"/api/calls/{call_id}").json()["turns"]

    assert [(t["speaker"], t["text"]) for t in turns] == [
        ("ai", CONSENT_WORDING),
        ("customer", "yes"),
        ("ai", AFTER_AGREEMENT),
    ]


def test_detail_repeats_the_summary_fields(signed_in):
    run_call(signed_in, "cust-aarav", ["no"], 3)
    summary = list_calls(signed_in)[0]

    detail = signed_in.client.get(f"/api/calls/{summary['id']}").json()

    assert {key: detail[key] for key in summary} == summary


def test_transcript_offsets_follow_the_clock(signed_in):
    with demo_call(signed_in) as call:
        signed_in.clock.advance(seconds=4)
        call.say("yes")
        call.wait_for_transcript(3)
    call_id = list_calls(signed_in)[0]["id"]

    offsets = [t["offsetMs"] for t in signed_in.client.get(f"/api/calls/{call_id}").json()["turns"]]

    assert offsets[0] == 0 and offsets[1:] == [4000, 4000]


def test_account_number_said_by_the_caller_is_masked_in_the_stored_transcript(signed_in):
    lines = run_call(signed_in, "cust-aarav", ["yes", f"my account is {ACCOUNT_NUMBER_AARAV}"], 5)
    call_id = list_calls(signed_in)[0]["id"]

    detail_text = signed_in.client.get(f"/api/calls/{call_id}").text

    assert "my account is XXXX 4821" in detail_text
    assert ACCOUNT_NUMBER_AARAV not in detail_text
    assert "my account is XXXX 4821" in [line["text"] for line in lines]


def test_full_account_number_never_appears_in_any_dashboard_response(signed_in):
    run_call(signed_in, "cust-aarav", ["yes", f"it is {ACCOUNT_NUMBER_AARAV}"], 5)
    call_id = list_calls(signed_in)[0]["id"]

    bodies = (
        signed_in.client.get("/api/calls").text + signed_in.client.get(f"/api/calls/{call_id}").text
    )

    assert not re.search(r"5012\d{8}", bodies)


def test_unknown_call_is_not_found(signed_in):
    response = signed_in.client.get("/api/calls/does-not-exist")

    assert (response.status_code, response.json()) == (404, {"detail": "Call not found."})


def test_call_detail_requires_sign_in(demo_app):
    with demo_call(demo_app):
        pass

    assert demo_app.client.get("/api/calls/whatever").status_code == 401


def test_refused_call_transcript_ends_with_the_handover_line(signed_in):
    run_call(signed_in, "cust-aarav", ["no"], 3)
    call_id = list_calls(signed_in)[0]["id"]

    turns = signed_in.client.get(f"/api/calls/{call_id}").json()["turns"]

    assert turns[-1]["text"] == AFTER_REFUSAL
