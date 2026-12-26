import re
from datetime import date, timedelta

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5,
    "sunday": 6,
}  # fmt: skip
MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}  # fmt: skip
ORDINAL_WORDS = [
    "first",
    "second",
    "third",
    "fourth",
    "fifth",
    "sixth",
    "seventh",
    "eighth",
    "ninth",
    "tenth",
    "eleventh",
    "twelfth",
    "thirteenth",
    "fourteenth",
    "fifteenth",
    "sixteenth",
    "seventeenth",
    "eighteenth",
    "nineteenth",
    "twentieth",
]
NUMBER_WORDS = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
]
MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))
SUFFIX = r"(?:st|nd|rd|th)"
DAY_THEN_MONTH = re.compile(
    rf"\b(\d{{1,2}}){SUFFIX}?\s+(?:of\s+)?({MONTH_NAMES})\b(?:,?\s+(\d{{4}}))?"
)
MONTH_THEN_DAY = re.compile(rf"\b({MONTH_NAMES})\s+(\d{{1,2}}){SUFFIX}?\b(?!\d)(?:,?\s+(\d{{4}}))?")
DAY_OF_MONTH = re.compile(
    rf"\b(\d{{1,2}}){SUFFIX}\b|\bthe\s+(\d{{1,2}})\b(?!\s*(?:k\b|rupees|rs\b|thousand|hundred|lakh))"
)
IN_DAYS = re.compile(r"\b(?:in|after)\s+(\d{1,2}|" + "|".join(NUMBER_WORDS) + r")\s+days?\b")
WEEKDAY = re.compile(r"\b(" + "|".join(WEEKDAYS) + r")\b")
DAYS_IN_A_WEEK = 7


def resolve_spoken_date(text: str, today: date) -> date | None:
    """One date the caller named in their own words, or None when there is none or it is unclear."""
    lowered = _with_ordinal_words_as_numbers(text.lower())
    dates = _month_and_day(lowered, today)
    without_months = DAY_THEN_MONTH.sub(" ", MONTH_THEN_DAY.sub(" ", lowered))
    dates += _relative_days(without_months, today)
    dates += _weekdays(without_months, today)
    dates += _days_of_month(without_months, today)
    dates += _in_days(without_months, today)
    return dates[0] if len(set(dates)) == 1 else None


def _with_ordinal_words_as_numbers(text: str) -> str:
    for tens, base in (("twenty", 20), ("thirty", 30)):
        for unit in range(1, 10):
            if base + unit <= 31:
                word = ORDINAL_WORDS[unit - 1]
                text = re.sub(rf"\b{tens}[\s-]{word}\b", f"{base + unit}th", text)
    text = re.sub(r"\bthirtieth\b", "30th", text)
    for number, word in enumerate(ORDINAL_WORDS, start=1):
        text = re.sub(rf"\b{word}\b", f"{number}th", text)
    return text


def _relative_days(text: str, today: date) -> list[date]:
    if re.search(r"\bday after tomorrow\b", text):
        return [today + timedelta(days=2)]
    found = []
    if re.search(r"\btomorrow\b", text):
        found.append(today + timedelta(days=1))
    if re.search(r"\btoday\b", text):
        found.append(today)
    return found


def _weekdays(text: str, today: date) -> list[date]:
    return [_next_weekday(WEEKDAYS[name], today) for name in WEEKDAY.findall(text)]


def _next_weekday(weekday: int, today: date) -> date:
    days_ahead = (weekday - today.weekday()) % DAYS_IN_A_WEEK or DAYS_IN_A_WEEK
    return today + timedelta(days=days_ahead)


def _in_days(text: str, today: date) -> list[date]:
    return [today + timedelta(days=_number(raw)) for raw in IN_DAYS.findall(text)]


def _number(raw: str) -> int:
    return int(raw) if raw.isdigit() else NUMBER_WORDS.index(raw) + 1


def _days_of_month(text: str, today: date) -> list[date]:
    found = []
    for with_suffix, after_the in DAY_OF_MONTH.findall(text):
        day = _upcoming_day_of_month(int(with_suffix or after_the), today)
        if day is not None:
            found.append(day)
    return found


def _upcoming_day_of_month(day: int, today: date) -> date | None:
    for months_ahead in range(3):
        index = today.month - 1 + months_ahead
        try:
            candidate = date(today.year + index // 12, index % 12 + 1, day)
        except ValueError:
            continue
        if candidate >= today:
            return candidate
    return None


def _month_and_day(text: str, today: date) -> list[date]:
    found = []
    for day, month, year in (
        *DAY_THEN_MONTH.findall(text),
        *((day, month, year) for month, day, year in MONTH_THEN_DAY.findall(text)),
    ):
        resolved = _in_year(int(day), MONTHS[month], int(year) if year else None, today)
        if resolved is not None:
            found.append(resolved)
    return found


def _in_year(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        if year is not None:
            return date(year, month, day)
        this_year = date(today.year, month, day)
        return this_year if this_year >= today else date(today.year + 1, month, day)
    except ValueError:
        return None
