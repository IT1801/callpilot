"""A borrower file is accepted only when it is clean: a campaign is all or nothing."""

from datetime import date
from pathlib import Path

from sqlmodel import Session

from callpilot.banking.loans import loan_directory
from callpilot.collections.csv_upload import MAX_ROWS, ParsedRow, UploadError, check_borrower_file

TODAY = date(2026, 12, 30)
LOANS = {
    "cust-aarav": {"loan-cust-aarav": True},
    "cust-diya": {"loan-cust-diya": True},
    "cust-rohan": {},
    "cust-ishita": {"loan-closed": False},
}
HEADER = "customer_id,loan_id,overdue_amount,overdue_since,timezone"
SAMPLE_FILE = Path(__file__).parents[2] / "samples" / "borrowers-sample.csv"


def check(*rows: str, header: str = HEADER, file_name: str = "borrowers.csv"):
    raw = "\n".join([header, *rows, ""]).encode()
    return check_borrower_file(file_name, raw, LOANS, TODAY)


def test_a_clean_file_has_no_errors_and_every_row_is_parsed():
    result = check(
        "cust-aarav,loan-cust-aarav,36900.00,2026-11-05,",
        "cust-diya,loan-cust-diya,12500,2026-12-01,Asia/Dubai",
    )

    assert result.errors == ()
    assert result.row_count == 2
    assert result.rows == (
        ParsedRow(2, "cust-aarav", "loan-cust-aarav", 3_690_000, date(2026, 11, 5), "Asia/Kolkata"),
        ParsedRow(3, "cust-diya", "loan-cust-diya", 1_250_000, date(2026, 12, 1), "Asia/Dubai"),
    )


def test_the_timezone_column_is_optional_and_a_blank_one_means_ist():
    result = check_borrower_file(
        "b.csv",
        b"customer_id,loan_id,overdue_amount,overdue_since\ncust-aarav,loan-cust-aarav,100,2026-11-05\n",
        LOANS,
        TODAY,
    )

    assert result.errors == ()
    assert result.rows[0].timezone == "Asia/Kolkata"


def test_an_amount_with_paise_is_stored_as_paise():
    result = check("cust-aarav,loan-cust-aarav,36900.5,2026-11-05,")

    assert result.rows[0].overdue_paise == 3_690_050


def test_the_repo_sample_file_is_clean_against_the_seeded_bank(seeded_engine):
    with Session(seeded_engine) as db:
        loans = loan_directory(db)

    result = check_borrower_file("borrowers-sample.csv", SAMPLE_FILE.read_bytes(), loans, TODAY)

    assert result.errors == ()
    assert [row.customer_id for row in result.rows] == ["cust-aarav", "cust-diya", "cust-karan"]
    assert result.rows[2].timezone == "Asia/Dubai"


def test_an_unknown_customer_is_an_error_naming_the_row_with_the_header_as_row_1():
    result = check(
        "cust-aarav,loan-cust-aarav,100,2026-11-05,",
        "cust-nobody,loan-x,100,2026-11-05,",
    )

    assert result.errors == (UploadError(3, "customer_id cust-nobody is not a Nova Bank customer"),)
    assert result.rows[0].row == 2


def test_a_loan_that_belongs_to_someone_else_is_an_error():
    result = check("cust-aarav,loan-cust-diya,100,2026-11-05,")

    assert result.errors == (
        UploadError(2, "loan_id loan-cust-diya does not belong to customer cust-aarav"),
    )


def test_a_loan_that_is_not_active_is_an_error():
    result = check("cust-ishita,loan-closed,100,2026-11-05,")

    assert result.errors == (UploadError(2, "loan_id loan-closed is not an active loan"),)


def test_every_row_error_is_listed_not_only_the_first():
    result = check(
        "cust-nobody,loan-x,100,2026-11-05,",
        "cust-aarav,loan-cust-aarav,0,2026-11-05,",
        "cust-diya,loan-cust-diya,100,2026-12-30,",
    )

    assert [error.row for error in result.errors] == [2, 3, 4]
    assert result.rows == ()


def test_an_amount_that_is_zero_negative_or_has_three_decimals_is_an_error():
    for amount in ("0", "-5", "10.123", "1,000", "abc", ""):
        result = check(f'cust-aarav,loan-cust-aarav,"{amount}",2026-11-05,')

        assert [error.row for error in result.errors] == [2], amount


def test_an_overdue_date_of_today_or_later_or_in_another_format_is_an_error():
    for since in ("2026-12-30", "2027-01-01", "05/11/2026", "2026-02-30", ""):
        result = check(f"cust-aarav,loan-cust-aarav,100,{since},")

        assert [error.row for error in result.errors] == [2], since


def test_an_overdue_date_of_yesterday_is_accepted():
    assert check("cust-aarav,loan-cust-aarav,100,2026-12-29,").errors == ()


def test_a_timezone_that_is_not_an_iana_name_is_an_error():
    result = check("cust-aarav,loan-cust-aarav,100,2026-11-05,Mars/Olympus")

    assert result.errors == (
        UploadError(2, "timezone Mars/Olympus is not a valid IANA timezone name"),
    )


def test_a_loan_listed_twice_names_the_earlier_row():
    result = check(
        "cust-aarav,loan-cust-aarav,100,2026-11-05,",
        "cust-aarav,loan-cust-aarav,200,2026-11-05,",
    )

    assert result.errors == (UploadError(3, "loan_id loan-cust-aarav repeats row 2"),)


# --- file-level errors stop the check ---


def test_a_missing_column_is_the_only_error_reported():
    result = check("cust-aarav,loan-cust-aarav,100", header="customer_id,loan_id,overdue_amount")

    assert result.errors == (UploadError(None, "The file is missing the column overdue_since"),)
    assert result.rows == ()


def test_an_unknown_column_is_a_file_error():
    result = check("cust-aarav,loan-cust-aarav,100,2026-11-05,,x", header=HEADER + ",phone")

    assert result.errors == (UploadError(None, "The file has an unknown column phone"),)


def test_a_file_that_is_not_utf8_is_a_file_error():
    result = check_borrower_file("b.csv", b"\xff\xfe\x00bad", LOANS, TODAY)

    assert result.errors == (UploadError(None, "The file is not a UTF-8 CSV"),)


def test_a_file_without_the_csv_extension_is_a_file_error():
    result = check("cust-aarav,loan-cust-aarav,100,2026-11-05,", file_name="borrowers.txt")

    assert result.errors == (UploadError(None, "The file must be a .csv file"),)


def test_a_file_with_only_a_header_is_a_file_error():
    assert check().errors == (UploadError(None, "The file has no borrower rows"),)


def test_a_file_of_exactly_one_thousand_rows_is_accepted_and_one_more_is_not():
    row = "cust-aarav,loan-cust-aarav,100,2026-11-05,"
    rows = [row.replace("loan-cust-aarav", f"loan-{i}") for i in range(MAX_ROWS + 1)]
    loans = {"cust-aarav": {f"loan-{i}": True for i in range(MAX_ROWS + 1)}}

    def run(count: int):
        raw = "\n".join([HEADER, *rows[:count], ""]).encode()
        return check_borrower_file("b.csv", raw, loans, TODAY)

    assert run(MAX_ROWS).errors == ()
    assert run(MAX_ROWS + 1).errors == (UploadError(None, "The file has more than 1,000 rows"),)
