"""The campaign API: a clean file creates a campaign, anything else creates nothing, and sign-in is needed."""

import pytest
from sqlmodel import Session, select

from callpilot.collections.models import Campaign, CampaignBorrower
from tests.collections_support import AARAV_ROW, LOAN_CAMPAIGN_NAME, TODAY_AT_TEN_UTC, borrower_file

DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"


@pytest.fixture
def demo(demo_app):
    demo_app.clock.now = TODAY_AT_TEN_UTC
    return demo_app


def upload(demo, *rows: str, name: str = LOAN_CAMPAIGN_NAME, file_name: str = "borrowers.csv"):
    return demo.client.post(
        "/api/campaigns",
        data={"name": name},
        files={"file": (file_name, borrower_file(*rows), "text/csv")},
    )


def stored_campaigns(demo) -> int:
    with Session(demo.engine) as db:
        return len(db.exec(select(Campaign)).all())


def test_a_clean_file_creates_a_campaign_with_its_borrowers_in_file_order(demo):
    demo.sign_in()

    response = upload(demo, AARAV_ROW, DIYA_ROW)

    assert response.status_code == 201
    body = response.json()
    assert (body["name"], body["status"], body["borrowerCount"]) == (LOAN_CAMPAIGN_NAME, "ready", 2)
    assert body["createdAtIst"] == "2026-12-30T15:30:00+05:30"
    with Session(demo.engine) as db:
        rows = db.exec(select(CampaignBorrower).order_by(CampaignBorrower.row)).all()
    assert [(row.row, row.customer_id, row.overdue_paise) for row in rows] == [
        (2, "cust-aarav", 3_690_000),
        (3, "cust-diya", 1_250_000),
    ]


def test_the_campaign_id_is_not_derived_from_its_name(demo):
    demo.sign_in()

    first = upload(demo, AARAV_ROW).json()["id"]
    second = upload(demo, AARAV_ROW).json()["id"]

    assert first != second
    assert "loan" not in first.lower()
    assert len(first) == 12


def test_a_file_with_one_bad_row_creates_no_campaign_and_lists_every_error_with_its_row(demo):
    demo.sign_in()

    response = upload(demo, AARAV_ROW, "cust-nobody,loan-x,100,2026-11-05,", "cust-diya,wrong,0,x,")

    assert response.status_code == 422
    assert [error["row"] for error in response.json()["errors"]] == [3, 4, 4, 4]
    assert response.json()["nameError"] is None
    assert stored_campaigns(demo) == 0


def test_a_missing_campaign_name_creates_nothing_and_says_so(demo):
    demo.sign_in()

    response = upload(demo, AARAV_ROW, name="   ")

    assert response.status_code == 422
    assert response.json() == {"errors": [], "nameError": "Enter a campaign name"}
    assert stored_campaigns(demo) == 0


def test_a_file_over_one_megabyte_is_refused_before_it_is_checked(demo):
    demo.sign_in()
    huge = b"customer_id,loan_id,overdue_amount,overdue_since\n" + b"x" * (1024 * 1024)

    response = demo.client.post(
        "/api/campaigns", data={"name": "Big"}, files={"file": ("big.csv", huge, "text/csv")}
    )

    assert response.status_code == 413
    assert stored_campaigns(demo) == 0


def test_the_preview_shows_the_file_name_and_row_count_and_stores_nothing(demo):
    demo.sign_in()

    response = demo.client.post(
        "/api/campaigns/preview",
        files={"file": ("my-borrowers.csv", borrower_file(AARAV_ROW, DIYA_ROW), "text/csv")},
    )

    assert response.json() == {"fileName": "my-borrowers.csv", "rowCount": 2, "errors": []}
    assert stored_campaigns(demo) == 0


def test_the_preview_lists_the_errors_of_a_bad_file(demo):
    demo.sign_in()

    response = demo.client.post(
        "/api/campaigns/preview",
        files={"file": ("b.csv", borrower_file("cust-nobody,loan-x,100,2026-11-05,"), "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["errors"] == [
        {"row": 2, "message": "customer_id cust-nobody is not a Nova Bank customer"}
    ]


def test_campaigns_are_listed_newest_first(demo):
    demo.sign_in()
    upload(demo, AARAV_ROW, name="Older")
    demo.clock.advance(minutes=10)
    upload(demo, AARAV_ROW, name="Newer")

    names = [campaign["name"] for campaign in demo.client.get("/api/campaigns").json()]

    assert names == ["Newer", "Older"]


def test_the_detail_shows_each_borrower_with_the_overdue_amount_and_nothing_secret(demo):
    demo.sign_in()
    campaign_id = upload(demo, AARAV_ROW).json()["id"]

    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()

    assert detail["total"] == 1
    assert detail["attempted"] == 0
    assert detail["callsMade"] == 0
    assert detail["outcomeCounts"] == {
        "connected": 0,
        "noAnswer": 0,
        "failed": 0,
        "optedOut": 0,
        "promiseToPay": 0,
    }
    [row] = detail["borrowers"]
    assert (row["row"], row["name"], row["loanId"], row["overdueAmountPaise"]) == (
        2,
        "Aarav Mehta",
        "loan-cust-aarav",
        3_690_000,
    )
    text = str(detail)
    for secret in ("1988-04-12", "4821", "phone", "passcode"):
        assert secret not in text


def test_the_detail_of_an_unknown_campaign_is_not_found(demo):
    demo.sign_in()

    assert demo.client.get("/api/campaigns/nope").status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/campaigns"),
        ("get", "/api/campaigns/anything"),
        ("post", "/api/campaigns"),
        ("post", "/api/campaigns/preview"),
        ("post", "/api/campaigns/anything/run"),
    ],
)
def test_every_campaign_route_needs_a_signed_in_user(demo, method, path):
    assert getattr(demo.client, method)(path).status_code == 401


# --- the softphone routes need no sign-in ---


def test_the_softphone_ring_stream_for_an_unknown_customer_is_not_found(demo):
    assert (
        demo.client.get("/api/softphone/events", params={"customerId": "nobody"}).status_code == 404
    )


def test_declining_with_an_unknown_ticket_is_accepted_and_does_nothing(demo):
    response = demo.client.post("/api/softphone/decline", json={"ticket": "made-up"})

    assert response.status_code == 204
