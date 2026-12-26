import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from callpilot.banking.loans import LoanDirectory
from callpilot.collections.models import DEFAULT_TIMEZONE

MAX_ROWS = 1000
MAX_FILE_BYTES = 1024 * 1024
REQUIRED_COLUMNS = ("customer_id", "loan_id", "overdue_amount", "overdue_since")
OPTIONAL_COLUMNS = ("timezone",)
AMOUNT_FORMAT = re.compile(r"^\d+(\.\d{1,2})?$")
DATE_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAISE_PER_RUPEE = 100


@dataclass(frozen=True)
class ParsedRow:
    row: int
    customer_id: str
    loan_id: str
    overdue_paise: int
    overdue_since: date
    timezone: str


@dataclass(frozen=True)
class UploadError:
    row: int | None
    message: str


@dataclass(frozen=True)
class UploadCheck:
    file_name: str
    row_count: int
    rows: tuple[ParsedRow, ...]
    errors: tuple[UploadError, ...]


def check_borrower_file(
    file_name: str, raw: bytes, loans: LoanDirectory, today_ist: date
) -> UploadCheck:
    records, file_error = _read_records(file_name, raw)
    if file_error is not None:
        return UploadCheck(file_name, 0, (), (UploadError(None, file_error),))
    rows, errors = _check_rows(records, loans, today_ist)
    return UploadCheck(file_name, len(records), tuple(rows), tuple(errors))


def _read_records(file_name: str, raw: bytes) -> tuple[list[tuple[int, dict]], str | None]:
    if not file_name.lower().endswith(".csv"):
        return [], "The file must be a .csv file"
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header_error = _header_error(reader.fieldnames)
        if header_error is not None:
            return [], header_error
        records = [(reader.line_num, record) for record in reader]
    except (UnicodeDecodeError, csv.Error):
        return [], "The file is not a UTF-8 CSV"
    if not records:
        return [], "The file has no borrower rows"
    if len(records) > MAX_ROWS:
        return [], f"The file has more than {MAX_ROWS:,} rows"
    return records, None


def _header_error(fieldnames: list[str] | None) -> str | None:
    columns = [name.strip() for name in fieldnames or []]
    for required in REQUIRED_COLUMNS:
        if required not in columns:
            return f"The file is missing the column {required}"
    for column in columns:
        if column not in REQUIRED_COLUMNS + OPTIONAL_COLUMNS:
            return f"The file has an unknown column {column}"
    return None


def _check_rows(
    records: list[tuple[int, dict]], loans: LoanDirectory, today_ist: date
) -> tuple[list[ParsedRow], list[UploadError]]:
    rows: list[ParsedRow] = []
    errors: list[UploadError] = []
    first_row_of_loan: dict[str, int] = {}
    for line_number, record in records:
        values = {name.strip(): (value or "").strip() for name, value in record.items() if name}
        problems = _row_problems(values, loans, today_ist)
        problems += _duplicate_problem(values, line_number, first_row_of_loan)
        errors += [UploadError(line_number, problem) for problem in problems]
        if not problems:
            rows.append(_to_parsed_row(line_number, values))
    return rows, errors


def _duplicate_problem(
    values: dict, line_number: int, first_row_of_loan: dict[str, int]
) -> list[str]:
    loan_id = values["loan_id"]
    earlier_row = first_row_of_loan.setdefault(loan_id, line_number)
    if loan_id and earlier_row != line_number:
        return [f"loan_id {loan_id} repeats row {earlier_row}"]
    return []


def _row_problems(values: dict, loans: LoanDirectory, today_ist: date) -> list[str]:
    checks = (
        _loan_problem(values["customer_id"], values["loan_id"], loans),
        _amount_problem(values["overdue_amount"]),
        _since_problem(values["overdue_since"], today_ist),
        _timezone_problem(values.get("timezone", "")),
    )
    return [problem for problem in checks if problem is not None]


def _loan_problem(customer_id: str, loan_id: str, loans: LoanDirectory) -> str | None:
    if not customer_id:
        return "customer_id is required"
    if not loan_id:
        return "loan_id is required"
    if customer_id not in loans:
        return f"customer_id {customer_id} is not a Nova Bank customer"
    if loan_id not in loans[customer_id]:
        return f"loan_id {loan_id} does not belong to customer {customer_id}"
    if not loans[customer_id][loan_id]:
        return f"loan_id {loan_id} is not an active loan"
    return None


def _amount_problem(amount: str) -> str | None:
    if not amount:
        return "overdue_amount is required"
    if AMOUNT_FORMAT.match(amount) and _paise(amount) > 0:
        return None
    return f"overdue_amount {amount} must be a plain number above 0 with up to 2 decimals"


def _since_problem(since: str, today_ist: date) -> str | None:
    if not since:
        return "overdue_since is required"
    if DATE_FORMAT.match(since) and _is_calendar_date_before(since, today_ist):
        return None
    return f"overdue_since {since} must be a date before today, written YYYY-MM-DD"


def _is_calendar_date_before(text: str, today_ist: date) -> bool:
    try:
        return date.fromisoformat(text) < today_ist
    except ValueError:
        return False


def _timezone_problem(name: str) -> str | None:
    if not name:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return f"timezone {name} is not a valid IANA timezone name"
    return None


def _to_parsed_row(line_number: int, values: dict) -> ParsedRow:
    return ParsedRow(
        row=line_number,
        customer_id=values["customer_id"],
        loan_id=values["loan_id"],
        overdue_paise=_paise(values["overdue_amount"]),
        overdue_since=date.fromisoformat(values["overdue_since"]),
        timezone=values.get("timezone") or DEFAULT_TIMEZONE,
    )


def _paise(amount: str) -> int:
    rupees, _, fraction = amount.partition(".")
    return int(rupees) * PAISE_PER_RUPEE + int(fraction.ljust(2, "0") or 0)
