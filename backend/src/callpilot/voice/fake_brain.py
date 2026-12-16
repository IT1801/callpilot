import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime

DEFAULT_REPLY = "I can't help with that here. Shall I connect you to a person?"
HUMAN_WORDS = ("person", "human", "agent", "supervisor", "someone")
ACCOUNT_WORDS = ("balance", "transaction", "emi", "loan", "account", "verify", "statement")
TRANSACTION_WORDS = ("transaction", "statement", "spent", "spend", "more")
EMI_WORDS = ("emi", "loan", "installment", "instalment")

ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
DAY_FIRST_DATE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
DAY_MONTH_NAME_YEAR = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?,?\s+(\d{4})"
)
MONTH_NAME_DAY_YEAR = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")
FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")


@dataclass(frozen=True)
class FakeToolCall:
    name: str
    arguments: dict = field(default_factory=dict)


FakeReply = str | FakeToolCall


def demo_reply(messages: Sequence, tool_names: Collection[str]) -> FakeReply:
    """A keyword-driven stand-in for the language model, so the whole call is playable offline."""
    last = messages[-1] if messages else {}
    if last.get("role") == "tool":
        return _say_tool_result(last.get("content", ""))
    return _react_to_caller(str(last.get("content", "")), tool_names)


def _react_to_caller(text: str, tool_names: Collection[str]) -> FakeReply:
    lowered = text.lower()
    heard = _heard_verification_items(text)
    if heard and "collect_verification" in tool_names:
        return FakeToolCall("collect_verification", heard)
    if _mentions(lowered, HUMAN_WORDS) and "request_human" in tool_names:
        return FakeToolCall("request_human")
    if _mentions(lowered, ACCOUNT_WORDS) and "collect_verification" in tool_names:
        return FakeToolCall("collect_verification")
    account_call = _account_tool_call(lowered, tool_names)
    if account_call is not None:
        return account_call
    if "decline_out_of_scope" in tool_names:
        return FakeToolCall("decline_out_of_scope")
    return DEFAULT_REPLY


def _account_tool_call(lowered: str, tool_names: Collection[str]) -> FakeToolCall | None:
    if "balance" in lowered and "get_balance" in tool_names:
        return FakeToolCall("get_balance")
    if _mentions(lowered, TRANSACTION_WORDS) and "get_recent_transactions" in tool_names:
        return FakeToolCall("get_recent_transactions", {"more": "more" in lowered})
    if _mentions(lowered, EMI_WORDS) and "get_next_emi" in tool_names:
        return FakeToolCall("get_next_emi")
    return None


def _mentions(lowered: str, words: tuple[str, ...]) -> bool:
    return any(word in lowered for word in words)


def _heard_verification_items(text: str) -> dict:
    heard = {}
    date_of_birth, remaining = _extract_date(text)
    if date_of_birth is not None:
        heard["date_of_birth"] = date_of_birth.isoformat()
    last_four = FOUR_DIGITS.search(remaining)
    if last_four is not None:
        heard["account_last_four"] = last_four.group()
    return heard


def _extract_date(text: str):
    candidates = (
        (ISO_DATE, lambda m: (m[1], m[2], m[3])),
        (DAY_FIRST_DATE, lambda m: (m[3], m[2], m[1])),
        (DAY_MONTH_NAME_YEAR, lambda m: (m[3], m[2], m[1])),
        (MONTH_NAME_DAY_YEAR, lambda m: (m[3], m[1], m[2])),
    )
    for pattern, year_month_day in candidates:
        match = pattern.search(text)
        parsed = _to_date(*year_month_day(match)) if match else None
        if parsed is not None:
            return parsed, text.replace(match.group(), " ")
    return None, text


def _to_date(year: str, month: str, day: str):
    month_number = month if month.isdigit() else month[:3].title()
    pattern = "%Y %m %d" if month.isdigit() else "%Y %b %d"
    try:
        return datetime.strptime(f"{year} {month_number} {day}", pattern).date()
    except ValueError:
        return None


def _say_tool_result(content: str) -> str:
    try:
        result = json.loads(content)
    except json.JSONDecodeError:
        return DEFAULT_REPLY
    if "error" in result:
        return "I'm sorry, I can't help with that."
    if "available_balance" in result:
        return f"Your available balance is {result['available_balance']}."
    if "transactions" in result:
        return _say_transactions(result)
    if "next_emi_due_date" in result:
        return f"Your next EMI of {result['amount']} is due on {result['next_emi_due_date']}."
    return result.get("note", DEFAULT_REPLY)


def _say_transactions(result: dict) -> str:
    if not result["transactions"]:
        return result["note"]
    sentences = [
        f"{item['date']}, {item['description']}, {item['amount']} {item['type']}."
        for item in result["transactions"]
    ]
    offer = " Would you like to hear more?" if result["more_available"] else ""
    return " ".join(sentences) + offer
