"""Calls made over the demo call socket show up on the Card security page, linked to their call."""

import json

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import CardBlockReason
from callpilot.conversation.models import Call
from callpilot.verification import passcode
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import (
    FIRST_CODE,
    agree_to_recording,
    drain,
    reach_confirmation,
    say_and_wait,
)
from tests.support import demo_call, wait_until

BLOCKS = "/api/card-security/blocks"
FAILED = "/api/card-security/failed-verifications"
WRONG_DATE_DETAILS = "my date of birth is 1990-01-01 and the last four digits are 7364"


@pytest.fixture
def app(make_demo_app, monkeypatch):
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(FIRST_CODE))
    return make_demo_app(llm_brain=demo_reply)


def call_ids_of(app, customer_id: str) -> list[str]:
    with Session(app.engine) as db:
        return [c.id for c in db.exec(select(Call).where(Call.customer_id == customer_id))]


def the_only_call_of(app, customer_id: str) -> Call:
    with Session(app.engine) as db:
        return db.exec(select(Call).where(Call.customer_id == customer_id)).one()


def block_a_lost_card(app, customer_id: str = "cust-diya") -> None:
    with demo_call(app, customer_id) as call:
        reach_confirmation(call)
        say_and_wait(call, "yes")


def fail_verification_asking_to_block(app, customer_id: str = "cust-diya") -> None:
    with app.free_supervisor(), demo_call(app, customer_id) as call:
        agree_to_recording(call)
        say_and_wait(call, "I lost my card")
        say_and_wait(call, WRONG_DATE_DETAILS)
        wait_until(lambda: the_only_call_of(app, customer_id).card_block_intent, "the intent")
        drain(call)


def fail_verification_asking_about_the_balance(app, customer_id: str = "cust-aarav") -> None:
    with app.free_supervisor(), demo_call(app, customer_id) as call:
        agree_to_recording(call)
        say_and_wait(call, "what is my balance")
        say_and_wait(call, "my date of birth is 1990-01-01 and the last four digits are 4821")
        drain(call)


def get_rows(app, path: str) -> list[dict]:
    app.sign_in()
    response = app.client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_blocked_lost_card_appears_on_the_blocks_tab_linked_to_its_call(app):
    block_a_lost_card(app)

    [row] = get_rows(app, BLOCKS)

    assert row["callId"] == the_only_call_of(app, "cust-diya").id
    assert (row["customerName"], row["cardType"], row["lastFour"], row["reason"]) == (
        "Diya Kapoor",
        "debit",
        "6183",
        "lost",
    )
    assert row["reference"].startswith("REF-")
    assert row["blockedAtIst"].endswith("+05:30")


def test_a_successful_block_adds_nothing_to_the_failed_attempts_tab(app):
    block_a_lost_card(app)

    assert get_rows(app, FAILED) == []


def test_a_failed_card_block_call_is_listed_as_a_card_block_failure_and_blocks_nothing(app):
    fail_verification_asking_to_block(app)

    [row] = get_rows(app, FAILED)

    assert row["callId"] == the_only_call_of(app, "cust-diya").id
    assert (row["customerName"], row["callType"], row["failedStep"]) == (
        "Diya Kapoor",
        "Card block",
        "Date of birth and digits",
    )
    assert row["atIst"].endswith("+05:30")
    assert get_rows(app, BLOCKS) == []


def test_a_failed_account_query_call_is_listed_as_an_account_query(app):
    fail_verification_asking_about_the_balance(app)

    [row] = get_rows(app, FAILED)

    assert row["callId"] == the_only_call_of(app, "cust-aarav").id
    assert (row["customerName"], row["callType"]) == ("Aarav Mehta", "Account query")


def test_each_row_links_to_its_own_call_when_blocks_and_failures_come_from_different_calls(app):
    fail_verification_asking_about_the_balance(app, "cust-aarav")
    fail_verification_asking_to_block(app, "cust-diya")
    block_a_lost_card(app, "cust-diya")

    [block] = get_rows(app, BLOCKS)
    failed = get_rows(app, FAILED)

    aarav_call = the_only_call_of(app, "cust-aarav").id
    failed_block_call = next(r["callId"] for r in failed if r["callType"] == "Card block")
    assert [(r["callId"], r["callType"]) for r in failed if r["callId"] == aarav_call] == [
        (aarav_call, "Account query")
    ]
    assert len(failed) == 2
    assert len({block["callId"], failed_block_call, aarav_call}) == 3
    assert {block["callId"], failed_block_call} == set(call_ids_of(app, "cust-diya"))


def test_the_call_a_row_links_to_opens_in_the_call_detail(app):
    block_a_lost_card(app)
    [row] = get_rows(app, BLOCKS)

    response = app.client.get(f"/api/calls/{row['callId']}")

    assert response.status_code == 200
    assert response.json()["customerName"] == "Diya Kapoor"


def test_the_pages_data_carries_no_passcode_and_nothing_the_caller_said(app):
    block_a_lost_card(app)
    fail_verification_asking_about_the_balance(app)

    body = json.dumps(get_rows(app, BLOCKS) + get_rows(app, FAILED))

    assert FIRST_CODE not in body
    assert "I lost my card" not in body and "my date of birth" not in body
    assert "501200007364" not in body and "501200004821" not in body


def intent_of_only_call(app, customer_id: str):
    return the_only_call_of(app, customer_id).card_block_intent


def test_a_lost_card_call_records_the_lost_intent_on_the_call(app):
    block_a_lost_card(app)

    assert intent_of_only_call(app, "cust-diya") is CardBlockReason.LOST


def test_a_stolen_card_call_records_the_stolen_intent_on_the_call(app):
    with demo_call(app, "cust-karan") as call:
        agree_to_recording(call)
        say_and_wait(call, "my card was stolen")
        wait_until(lambda: intent_of_only_call(app, "cust-karan"), "the intent")

    assert intent_of_only_call(app, "cust-karan") is CardBlockReason.STOLEN


def test_an_account_query_call_leaves_the_card_block_intent_empty(app):
    fail_verification_asking_about_the_balance(app)

    assert intent_of_only_call(app, "cust-aarav") is None
