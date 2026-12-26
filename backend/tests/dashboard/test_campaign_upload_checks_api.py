"""The borrower file is checked row by row through the API, and nothing is stored unless it is clean."""

from pathlib import Path

import pytest
from sqlmodel import Session, select

from callpilot.collections.csv_upload import MAX_FILE_BYTES
from callpilot.collections.models import Campaign, CampaignBorrower
from tests.collections_support import AARAV_ROW, CSV_HEADER, TODAY_AT_TEN_UTC, borrower_file

ERRORS_SAMPLE = Path(__file__).parents[2] / "samples" / "borrowers-with-errors.csv"
CLEAN_SAMPLE = Path(__file__).parents[2] / "samples" / "borrowers-sample.csv"
DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
ONE_MEGABYTE = 1024 * 1024


@pytest.fixture
def demo(demo_app):
    demo_app.clock.now = TODAY_AT_TEN_UTC  # 30 December 2026 in India
    demo_app.sign_in()
    return demo_app


def preview(demo, raw: bytes, file_name: str = "borrowers.csv"):
    return demo.client.post("/api/campaigns/preview", files={"file": (file_name, raw, "text/csv")})


def create(demo, raw: bytes, name: str = "Wave", file_name: str = "borrowers.csv"):
    return demo.client.post(
        "/api/campaigns", data={"name": name}, files={"file": (file_name, raw, "text/csv")}
    )


def errors_of(demo, *rows: str, header: str = CSV_HEADER) -> list[dict]:
    raw = "\n".join([header, *rows, ""]).encode()
    return preview(demo, raw).json()["errors"]


def stored_rows(demo) -> tuple[int, int]:
    with Session(demo.engine) as db:
        return (
            len(db.exec(select(Campaign)).all()),
            len(db.exec(select(CampaignBorrower)).all()),
        )


# --- row checks, with the exact message and the row number ---


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (
            "cust-nobody,loan-x,100,2026-11-05,",
            "customer_id cust-nobody is not a Nova Bank customer",
        ),
        (
            "cust-aarav,loan-cust-diya,100,2026-11-05,",
            "loan_id loan-cust-diya does not belong to customer cust-aarav",
        ),
        (
            "cust-ishita,loan-cust-ishita,100,2026-11-05,",
            "loan_id loan-cust-ishita is not an active loan",
        ),
        ("cust-aarav,loan-cust-aarav,,2026-11-05,", "overdue_amount is required"),
        ("cust-aarav,loan-cust-aarav,100,,", "overdue_since is required"),
        (",loan-cust-aarav,100,2026-11-05,", "customer_id is required"),
        ("cust-aarav,,100,2026-11-05,", "loan_id is required"),
        (
            'cust-aarav,loan-cust-aarav,"36,900.00",2026-11-05,',
            "overdue_amount 36,900.00 must be a plain number above 0 with up to 2 decimals",
        ),
        (
            "cust-aarav,loan-cust-aarav,0,2026-11-05,",
            "overdue_amount 0 must be a plain number above 0 with up to 2 decimals",
        ),
        (
            "cust-aarav,loan-cust-aarav,10.123,2026-11-05,",
            "overdue_amount 10.123 must be a plain number above 0 with up to 2 decimals",
        ),
        (
            "cust-aarav,loan-cust-aarav,-5,2026-11-05,",
            "overdue_amount -5 must be a plain number above 0 with up to 2 decimals",
        ),
        (
            "cust-aarav,loan-cust-aarav,Rs100,2026-11-05,",
            "overdue_amount Rs100 must be a plain number above 0 with up to 2 decimals",
        ),
        (
            "cust-aarav,loan-cust-aarav,100,05/11/2026,",
            "overdue_since 05/11/2026 must be a date before today, written YYYY-MM-DD",
        ),
        (
            "cust-aarav,loan-cust-aarav,100,2026-12-30,",
            "overdue_since 2026-12-30 must be a date before today, written YYYY-MM-DD",
        ),
        (
            "cust-aarav,loan-cust-aarav,100,2099-01-01,",
            "overdue_since 2099-01-01 must be a date before today, written YYYY-MM-DD",
        ),
        (
            "cust-aarav,loan-cust-aarav,100,2026-02-30,",
            "overdue_since 2026-02-30 must be a date before today, written YYYY-MM-DD",
        ),
        (
            "cust-aarav,loan-cust-aarav,100,2026-11-05,Mars/Olympus",
            "timezone Mars/Olympus is not a valid IANA timezone name",
        ),
    ],
)
def test_a_bad_row_is_refused_with_its_exact_message_and_the_first_data_row_is_row_2(
    demo, row, message
):
    assert errors_of(demo, row) == [{"row": 2, "message": message}]


@pytest.mark.parametrize("cell", ["", "   "], ids=["empty", "blank"])
def test_an_empty_amount_or_date_cell_says_required_without_a_stray_space(demo, cell):
    [amount_error] = errors_of(demo, f"cust-aarav,loan-cust-aarav,{cell},2026-11-05,")
    [since_error] = errors_of(demo, f"cust-aarav,loan-cust-aarav,100,{cell},")

    assert amount_error == {"row": 2, "message": "overdue_amount is required"}
    assert since_error == {"row": 2, "message": "overdue_since is required"}
    assert "  " not in amount_error["message"] + since_error["message"]


def test_a_bad_row_after_a_clean_one_is_row_3_because_the_header_is_row_1(demo):
    errors = errors_of(demo, AARAV_ROW, "cust-nobody,loan-x,100,2026-11-05,")

    assert errors == [{"row": 3, "message": "customer_id cust-nobody is not a Nova Bank customer"}]


def test_a_customer_missing_and_a_bad_amount_on_one_row_are_both_listed_for_that_row(demo):
    errors = errors_of(demo, "cust-nobody,loan-x,0,2026-11-05,")

    assert [error["row"] for error in errors] == [2, 2]
    assert [error["message"].split()[0] for error in errors] == ["customer_id", "overdue_amount"]


def test_a_loan_listed_twice_names_the_earlier_row_not_the_row_before(demo):
    errors = errors_of(demo, AARAV_ROW, DIYA_ROW, "cust-aarav,loan-cust-aarav,50,2026-11-05,")

    assert errors == [{"row": 4, "message": "loan_id loan-cust-aarav repeats row 2"}]


def test_an_empty_timezone_means_ist_and_so_does_a_file_without_the_timezone_column(demo):
    with_blank = create(demo, borrower_file(AARAV_ROW), name="Blank")
    without_column = create(
        demo,
        b"customer_id,loan_id,overdue_amount,overdue_since\ncust-aarav,loan-cust-aarav,100,2026-11-05\n",
        name="No column",
    )

    assert (with_blank.status_code, without_column.status_code) == (201, 201)
    with Session(demo.engine) as db:
        zones = [borrower.timezone for borrower in db.exec(select(CampaignBorrower))]
    assert zones == ["Asia/Kolkata", "Asia/Kolkata"]


def test_a_given_timezone_is_kept(demo):
    create(demo, borrower_file("cust-karan,loan-cust-karan,45000,2026-10-15,Asia/Dubai"))

    with Session(demo.engine) as db:
        assert db.exec(select(CampaignBorrower.timezone)).one() == "Asia/Dubai"


def test_the_newest_customer_vikram_can_be_in_a_file(demo):
    assert errors_of(demo, "cust-vikram,loan-cust-vikram,15250,2026-10-20,") == []


# --- file-level errors have no row ---


@pytest.mark.parametrize(
    ("raw", "file_name", "message"),
    [
        (borrower_file(AARAV_ROW), "borrowers.txt", "The file must be a .csv file"),
        (b"\xff\xfe\x00bad", "borrowers.csv", "The file is not a UTF-8 CSV"),
        (
            b"customer_id,loan_id,overdue_amount\ncust-aarav,loan-cust-aarav,100\n",
            "borrowers.csv",
            "The file is missing the column overdue_since",
        ),
        (
            (CSV_HEADER + ",phone\n" + AARAV_ROW + ",x\n").encode(),
            "borrowers.csv",
            "The file has an unknown column phone",
        ),
        ((CSV_HEADER + "\n").encode(), "borrowers.csv", "The file has no borrower rows"),
    ],
    ids=["not-csv", "not-utf8", "missing-column", "unknown-column", "no-rows"],
)
def test_a_bad_file_is_refused_as_a_whole_with_one_error_that_has_no_row(
    demo, raw, file_name, message
):
    body = preview(demo, raw, file_name).json()

    assert body["errors"] == [{"row": None, "message": message}]
    assert create(demo, raw, file_name=file_name).status_code == 422
    assert stored_rows(demo) == (0, 0)


def thousand_rows(count: int) -> bytes:
    rows = [AARAV_ROW] * count
    return "\n".join([CSV_HEADER, *rows, ""]).encode()


def test_one_thousand_rows_are_read_and_checked_row_by_row(demo):
    body = preview(demo, thousand_rows(1000)).json()

    assert body["rowCount"] == 1000
    assert all(error["row"] is not None for error in body["errors"])
    assert body["errors"][0] == {"row": 3, "message": "loan_id loan-cust-aarav repeats row 2"}
    assert len(body["errors"]) == 999


def test_one_thousand_and_one_rows_are_refused_as_a_whole(demo):
    body = preview(demo, thousand_rows(1001)).json()

    assert body["errors"] == [{"row": None, "message": "The file has more than 1,000 rows"}]


# --- the 1 MB limit ---


def padded_to(size: int) -> bytes:
    """A clean one-row file, padded with blank lines (which a CSV reader skips) to exactly size."""
    raw = borrower_file(AARAV_ROW)
    return raw + b"\n" * (size - len(raw))


def test_a_file_of_exactly_one_megabyte_is_read_and_checked(demo):
    raw = padded_to(ONE_MEGABYTE)
    assert len(raw) == MAX_FILE_BYTES

    assert preview(demo, raw).json() == {"fileName": "borrowers.csv", "rowCount": 1, "errors": []}
    assert create(demo, raw).status_code == 201


def test_a_file_one_byte_over_one_megabyte_is_refused_with_413_on_preview_and_create(demo):
    raw = padded_to(ONE_MEGABYTE + 1)

    assert preview(demo, raw).status_code == 413
    assert create(demo, raw).status_code == 413
    assert stored_rows(demo) == (0, 0)


# --- the campaign name ---


def test_a_missing_name_is_refused_with_the_name_message_and_stores_nothing(demo):
    response = create(demo, borrower_file(AARAV_ROW), name="")

    assert response.status_code == 422
    assert response.json() == {"errors": [], "nameError": "Enter a campaign name"}
    assert stored_rows(demo) == (0, 0)


def test_a_missing_name_and_a_bad_row_are_both_reported(demo):
    response = create(demo, borrower_file("cust-nobody,loan-x,100,2026-11-05,"), name=" ")

    assert response.json()["nameError"] == "Enter a campaign name"
    assert [error["row"] for error in response.json()["errors"]] == [2]


# --- all or nothing ---


def test_a_file_with_one_bad_row_among_good_ones_stores_no_campaign_and_no_borrowers(demo):
    raw = borrower_file(AARAV_ROW, DIYA_ROW, "cust-nobody,loan-x,100,2026-11-05,")

    response = create(demo, raw)

    assert response.status_code == 422
    assert stored_rows(demo) == (0, 0)


def test_a_clean_file_stores_the_campaign_and_every_borrower_together(demo):
    response = create(demo, borrower_file(AARAV_ROW, DIYA_ROW))

    assert response.status_code == 201
    assert stored_rows(demo) == (1, 2)


def test_a_refused_create_leaves_an_earlier_campaign_untouched(demo):
    create(demo, borrower_file(AARAV_ROW), name="Earlier")

    create(demo, borrower_file("cust-nobody,loan-x,100,2026-11-05,"), name="Refused")

    assert stored_rows(demo) == (1, 1)


# --- the samples ---


def test_the_errors_sample_gives_exactly_one_error_per_data_row_in_file_order(demo):
    body = preview(demo, ERRORS_SAMPLE.read_bytes(), "borrowers-with-errors.csv").json()

    assert body["rowCount"] == 8
    assert body["errors"] == [
        {
            "row": 2,
            "message": "overdue_amount 36,900.00 must be a plain number above 0 with up to 2 decimals",
        },
        {
            "row": 3,
            "message": "overdue_since 05/11/2026 must be a date before today, written YYYY-MM-DD",
        },
        {
            "row": 4,
            "message": "overdue_since 2099-01-01 must be a date before today, written YYYY-MM-DD",
        },
        {"row": 5, "message": "timezone Mars/Olympus is not a valid IANA timezone name"},
        {"row": 6, "message": "customer_id cust-nobody is not a Nova Bank customer"},
        {"row": 7, "message": "loan_id loan-cust-ishita is not an active loan"},
        {
            "row": 8,
            "message": "loan_id loan-nobody-2 does not belong to customer cust-aarav",
        },
        {"row": 9, "message": "loan_id loan-cust-aarav repeats row 2"},
    ]


def test_the_errors_sample_cannot_create_a_campaign(demo):
    response = create(demo, ERRORS_SAMPLE.read_bytes(), file_name="borrowers-with-errors.csv")

    assert response.status_code == 422
    assert len(response.json()["errors"]) == 8
    assert stored_rows(demo) == (0, 0)


def test_the_clean_sample_creates_a_campaign_of_three_borrowers(demo):
    response = create(demo, CLEAN_SAMPLE.read_bytes(), file_name="borrowers-sample.csv")

    assert response.status_code == 201
    assert response.json()["borrowerCount"] == 3
    assert stored_rows(demo) == (1, 3)


def test_the_preview_reads_the_same_bytes_the_create_does(demo):
    raw = borrower_file(AARAV_ROW, DIYA_ROW)

    assert preview(demo, raw).json()["rowCount"] == create(demo, raw).json()["borrowerCount"]
