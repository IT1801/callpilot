"""GET /api/card-security/*: who may read the page's data, what a row looks like, what it hides."""

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import Account, Card, CardBlockReason
from callpilot.conversation.models import Speaker
from tests.card_security_support import (
    AuditWriter,
    add_block,
    add_call,
    add_turn,
    minutes_after_start,
)
from tests.conftest import SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD

BLOCKS = "/api/card-security/blocks"
FAILED = "/api/card-security/failed-verifications"
ENDPOINTS = [BLOCKS, FAILED]
SECOND_SUPERVISOR_EMAIL = "meera.iyer@novabank.example"

DISTINCTIVE_PHRASE = "my pet flamingo is called Zubin"
SPOKEN_PASSCODE = "739158"
DIYA_ACCOUNT_NUMBER = "501200007364"
DIYA_DATE_OF_BIRTH = "1991-09-23"


def seed_one_block_and_one_failed_attempt(demo_app) -> None:
    engine = demo_app.engine
    add_call(engine, "call-1", "cust-diya", card_block_intent=CardBlockReason.LOST)
    add_turn(engine, "call-1", Speaker.CUSTOMER, DISTINCTIVE_PHRASE)
    add_turn(engine, "call-1", Speaker.CUSTOMER, f"my code is {SPOKEN_PASSCODE}")
    add_turn(engine, "call-1", Speaker.CUSTOMER, f"{DIYA_ACCOUNT_NUMBER} born {DIYA_DATE_OF_BIRTH}")
    add_block(
        engine, "REF-AAAAAAAA", "call-1", "cust-diya", ["card-cust-diya-debit"],
        blocked_at=minutes_after_start(5),
    )  # fmt: skip
    writer = AuditWriter(engine)
    writer.verification_result("call-1", "failed")
    writer.passcode_outcome("call-1", "wrong", ends_verification=True)


# --- who may call ---


@pytest.mark.parametrize("path", ENDPOINTS)
def test_the_endpoint_needs_sign_in(demo_app, path):
    assert demo_app.client.get(path).status_code == 401


@pytest.mark.parametrize("path", ENDPOINTS)
def test_the_endpoint_needs_sign_in_even_when_there_is_data(demo_app, path):
    seed_one_block_and_one_failed_attempt(demo_app)

    response = demo_app.client.get(path)

    assert response.status_code == 401
    assert "REF-AAAAAAAA" not in response.text and "Diya" not in response.text


@pytest.mark.parametrize("path", ENDPOINTS)
@pytest.mark.parametrize(
    "email", [SUPERVISOR_EMAIL, SECOND_SUPERVISOR_EMAIL], ids=["priya", "meera"]
)
def test_any_signed_in_supervisor_can_read_the_endpoint(demo_app, path, email):
    demo_app.sign_in(email, SUPERVISOR_PASSWORD)

    assert demo_app.client.get(path).status_code == 200


@pytest.mark.parametrize("path", ENDPOINTS)
def test_a_fresh_database_answers_with_an_empty_list(demo_app, path):
    demo_app.sign_in()

    response = demo_app.client.get(path)

    assert (response.status_code, response.json()) == (200, [])


# --- the rows ---


def test_a_block_row_is_camel_case_and_has_exactly_the_page_columns(demo_app):
    seed_one_block_and_one_failed_attempt(demo_app)
    demo_app.sign_in()

    [row] = demo_app.client.get(BLOCKS).json()

    assert row == {
        "callId": "call-1",
        "customerName": "Diya Kapoor",
        "cardType": "debit",
        "lastFour": "6183",
        "reason": "lost",
        "reference": "REF-AAAAAAAA",
        "blockedAtIst": "2026-03-02T15:35:00+05:30",
    }


def test_a_failed_attempt_row_is_camel_case_and_has_exactly_the_page_columns(demo_app):
    seed_one_block_and_one_failed_attempt(demo_app)
    demo_app.sign_in()

    rows = demo_app.client.get(FAILED).json()

    assert rows == [
        {
            "callId": "call-1",
            "customerName": "Diya Kapoor",
            "callType": "Card block",
            "failedStep": "Passcode wrong",
            "atIst": "2026-03-02T15:32:00+05:30",
        },
        {
            "callId": "call-1",
            "customerName": "Diya Kapoor",
            "callType": "Card block",
            "failedStep": "Date of birth and digits",
            "atIst": "2026-03-02T15:31:00+05:30",
        },
    ]


def test_a_suspected_fraud_block_is_sent_with_the_reason_suspected_fraud(demo_app):
    add_call(demo_app.engine, "call-1", "cust-diya")
    add_block(
        demo_app.engine, "REF-AAAAAAAA", "call-1", "cust-diya", ["card-cust-diya-debit"],
        reason=CardBlockReason.SUSPECTED_FRAUD,
    )  # fmt: skip
    demo_app.sign_in()

    assert [r["reason"] for r in demo_app.client.get(BLOCKS).json()] == ["suspected_fraud"]


# --- privacy ---


@pytest.mark.parametrize("path", ENDPOINTS)
def test_the_response_carries_nothing_the_caller_said(demo_app, path):
    seed_one_block_and_one_failed_attempt(demo_app)
    demo_app.sign_in()

    body = demo_app.client.get(path).text

    assert "flamingo" not in body and "Zubin" not in body


@pytest.mark.parametrize("path", ENDPOINTS)
def test_the_response_carries_no_passcode_no_account_number_and_no_date_of_birth(demo_app, path):
    seed_one_block_and_one_failed_attempt(demo_app)
    demo_app.sign_in()

    body = demo_app.client.get(path).text

    assert SPOKEN_PASSCODE not in body
    assert DIYA_ACCOUNT_NUMBER not in body
    assert DIYA_DATE_OF_BIRTH not in body


def test_a_block_row_shows_only_the_last_four_of_the_card(demo_app):
    seed_one_block_and_one_failed_attempt(demo_app)
    demo_app.sign_in()
    with Session(demo_app.engine) as db:
        account_numbers = [a.account_number for a in db.exec(select(Account))]
        card_ids = [c.id for c in db.exec(select(Card))]

    [row] = demo_app.client.get(BLOCKS).json()

    assert len(row["lastFour"]) == 4
    assert set(row) & {"cardNumber", "accountNumber", "accountId", "cardId"} == set()
    assert not any(number in str(row) for number in account_numbers)
    assert not any(card_id in str(row) for card_id in card_ids)
