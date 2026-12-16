import re

from callpilot.conversation.models import Speaker

MASK = "••••"
LONG_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){8,17}\d(?!\d)")


def mask_account_number(account_number: str) -> str:
    return f"XXXX {account_number[-4:]}"


def mask_phone(phone: str) -> str:
    country_code, *groups = phone.split(" ")
    return f"{country_code} ••••• {groups[-1]}"


def mask_account_numbers_in(text: str) -> str:
    return LONG_DIGIT_RUN.sub(_mask_digit_run, text)


def mask_turn_text(text: str, speaker: Speaker, is_collecting_verification: bool) -> str:
    if speaker is Speaker.CUSTOMER and is_collecting_verification:
        return MASK
    return mask_account_numbers_in(text)


def _mask_digit_run(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group())
    return mask_account_number(digits)
