import re
from datetime import date

from callpilot.conversation.models import Speaker

MASK = "••••"
LONG_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){8,17}\d(?!\d)")
MONTH_NAMES = (
    "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    "sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
NUMERIC_DATE = r"(?<!\d)(?:\d{4}[/.-]\d{1,2}[/.-]\d{1,2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})(?!\d)"
NUMBER_WORDS = (
    "zero|oh|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    "fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
    "ninety|hundred|thousand|double|triple|first|second|third|fourth|fifth|sixth|seventh|eighth|"
    "ninth|tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|"
    "eighteenth|nineteenth|twentieth|thirtieth"
)
NUMBER_TOKEN = rf"\b(?:{NUMBER_WORDS})\b|(?<!\d)(?<!XXXX )\d{{1,4}}(?:st|nd|rd|th)?(?!\d)"
MONTH_TOKEN = rf"\b(?:{MONTH_NAMES})\b\.?"
TOKEN_SEPARATOR = r"(?:[\s,\-…]|\.{2,}|\.(?=\s))+(?:of\s+)?"
NUMBER_RUN = re.compile(
    rf"(?:{MONTH_TOKEN}|{NUMBER_TOKEN})(?:{TOKEN_SEPARATOR}(?:{MONTH_TOKEN}|{NUMBER_TOKEN}))*",
    re.IGNORECASE,
)
NUMBER_TOKEN_PATTERN = re.compile(NUMBER_TOKEN, re.IGNORECASE)
MONTH_TOKEN_PATTERN = re.compile(MONTH_TOKEN, re.IGNORECASE)
LAST_FOUR_PATTERN = re.compile(r"\d{4}")
NUMERIC_DATE_PATTERN = re.compile(NUMERIC_DATE)
PUNCTUATED_DIGIT_RUN = re.compile(r"\d(?:[\W_]*\d)*")
PASSCODE_MIN_DIGITS = 3
MEDIUM_DIGIT_RUN = re.compile(r"(?<!\d)(?<!XXXX )\d{5,8}(?!\d)")


def mask_account_number(account_number: str) -> str:
    return f"XXXX {account_number[-4:]}"


def mask_phone(phone: str) -> str:
    country_code, *groups = phone.split(" ")
    return f"{country_code} ••••• {groups[-1]}"


def mask_account_numbers_in(text: str) -> str:
    return LONG_DIGIT_RUN.sub(_mask_digit_run, text)


def mask_verification_values_in(text: str) -> str:
    without_account_numbers = mask_account_numbers_in(text)
    without_numeric_dates = NUMERIC_DATE_PATTERN.sub(MASK, without_account_numbers)
    without_digit_runs = MEDIUM_DIGIT_RUN.sub(MASK, without_numeric_dates)
    return NUMBER_RUN.sub(_mask_run_that_looks_like_a_value, without_digit_runs)


def mask_passcode_material_in(text: str) -> str:
    without_digit_runs = PUNCTUATED_DIGIT_RUN.sub(_mask_run_of_code_digits, text)
    return mask_verification_values_in(without_digit_runs)


def contains_spoken_number_run(text: str) -> bool:
    """While waiting for the passcode: any run of digits or number words may be the code."""
    return mask_passcode_material_in(text) != text


def mask_exact_values(text: str, date_of_birth: date | None, last_four: str | None) -> str:
    masked = text
    for spoken_form in _spoken_forms(date_of_birth, last_four):
        masked = re.sub(spoken_form, MASK, masked, flags=re.IGNORECASE)
    return masked


def mask_turn_text(
    text: str,
    speaker: Speaker,
    is_collecting_verification: bool,
    redact_verification_values: bool = False,
    is_awaiting_passcode: bool = False,
) -> str:
    if speaker is Speaker.CUSTOMER and is_collecting_verification:
        return MASK
    if speaker is Speaker.CUSTOMER and is_awaiting_passcode:
        return mask_passcode_material_in(text)
    if speaker in (Speaker.CUSTOMER, Speaker.AI) and redact_verification_values:
        return mask_verification_values_in(text)
    return mask_account_numbers_in(text)


def _mask_run_of_code_digits(match: re.Match[str]) -> str:
    digit_count = len(re.findall(r"\d", match.group()))
    return MASK if digit_count >= PASSCODE_MIN_DIGITS else match.group()


def _mask_run_that_looks_like_a_value(match: re.Match[str]) -> str:
    run = match.group()
    number_count = len(NUMBER_TOKEN_PATTERN.findall(run))
    has_month = MONTH_TOKEN_PATTERN.search(run) is not None
    is_four_digits = LAST_FOUR_PATTERN.fullmatch(run.strip()) is not None
    if number_count >= 2 or (has_month and number_count >= 1) or is_four_digits:
        return MASK
    return run


def _spoken_forms(date_of_birth: date | None, last_four: str | None) -> list[str]:
    forms = []
    if date_of_birth is not None:
        forms += _date_forms(date_of_birth)
    if last_four is not None:
        forms.append(r"[\s-]*".join(last_four))
    return sorted(set(forms), key=len, reverse=True)


def _date_forms(date_of_birth: date) -> list[str]:
    day, month, year = date_of_birth.day, date_of_birth.month, date_of_birth.year
    month_names = (date_of_birth.strftime("%B"), date_of_birth.strftime("%b"))
    days = _day_forms(day)
    separator = r"[/.\s-]*"
    return [
        *[rf"{d}\s+(?:of\s+)?{m}\.?,?\s+{year}" for d in days for m in month_names],
        *[rf"{m}\.?\s+{d},?\s+{year}" for d in days for m in month_names],
        *[
            rf"(?<!\d){d}{separator}{m}{separator}{year}(?!\d)"
            for d in days
            for m in (str(month), f"{month:02}")
        ],
        *[
            rf"(?<!\d){year}{separator}{m}{separator}{d}(?!\d)"
            for d in (str(day), f"{day:02}")
            for m in (str(month), f"{month:02}")
        ],
        str(year),
    ]


def _day_forms(day: int) -> list[str]:
    return [str(day), f"{day:02}", f"{day}(?:st|nd|rd|th)"]


def _mask_digit_run(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group())
    return mask_account_number(digits)
