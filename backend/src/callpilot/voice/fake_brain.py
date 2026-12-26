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

CARD_REASON_WORDS = (
    ("stolen", "stolen"),
    ("stole", "stolen"),
    ("fraud", "suspected_fraud"),
    ("unauthori", "suspected_fraud"),
    ("misuse", "suspected_fraud"),
    ("using my", "suspected_fraud"),
    ("lost", "lost"),
    ("missing", "lost"),
    ("block", "lost"),
)

RESEND_PHRASES = (
    "didn't arrive", "did not arrive", "not arrived", "didn't get", "did not get",
    "didn't receive", "did not receive", "not received", "haven't received", "haven't got",
    "never came", "send it again", "send again", "send another", "send a new", "new code",
    "resend",
)  # fmt: skip

ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
DAY_FIRST_DATE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
DAY_MONTH_NAME_YEAR = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]{3,9})\.?,?\s+(\d{4})"
)
MONTH_NAME_DAY_YEAR = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")
FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")
RIGHT_PARTY_PHRASES = (
    ("wrong number", "wrong_number"),
    ("why", "asks_why"),
    ("she's out", "not_available"),
    ("he's out", "not_available"),
    ("not here", "not_available"),
    ("not available", "not_available"),
    ("wife", "third_party"),
    ("husband", "third_party"),
    ("brother", "third_party"),
    ("sister", "third_party"),
    ("mother", "third_party"),
    ("father", "third_party"),
    ("it's me", "it_is_me"),
    ("it is me", "it_is_me"),
    ("speaking", "it_is_me"),
    ("yes", "it_is_me"),
)
PROMISE = re.compile(r"(\d[\d,]*)\D{0,12}?(\d{4}-\d{2}-\d{2})")
AMOUNT = re.compile(r"(?<![\d-])(\d[\d,]*)\s?(k)?\b(?!-)", re.IGNORECASE)
SPOKEN_DATE = re.compile(
    r"\b(?:tomorrow|today|(?:next |this )?(?:monday|tuesday|wednesday|thursday|friday|saturday"
    r"|sunday)|the \d{1,2}(?:st|nd|rd|th)?|\d{1,2}(?:st|nd|rd|th)\b)",
    re.IGNORECASE,
)
CONTACT_REQUEST_WORDS = (
    ("stop calling", "stop_calling"),
    ("don't call", "stop_calling"),
    ("do not call", "stop_calling"),
    ("never call", "stop_calling"),
    ("remove my number", "stop_calling"),
    ("dispute", "dispute"),
    ("already paid", "dispute"),
    ("not my loan", "dispute"),
    ("isn't my", "dispute"),
    ("not mine", "dispute"),
)
PERSON_WORDS = ("person", "human", "supervisor", "agent")
CANNOT_COMMIT_PHRASES = ("can't commit", "cannot commit", "can't promise", "not sure when")
BAD_TIME_PHRASES = ("bad time", "not a good time", "busy right now")
CARD_SELECTION = re.compile(r"\b(?:all|both|every|debit|credit)\b|(?<!\d)\d{4}(?!\d)")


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
    if CARD_SELECTION.search(lowered) and "choose_card_to_block" in tool_names:
        return FakeToolCall("choose_card_to_block", {"selection": text})
    outbound_call = _outbound_tool_call(text, lowered, tool_names)
    if outbound_call is not None:
        return outbound_call
    heard = _heard_verification_items(text)
    if heard and "collect_verification" in tool_names:
        return FakeToolCall("collect_verification", heard)
    if _mentions(lowered, RESEND_PHRASES) and "resend_passcode" in tool_names:
        return FakeToolCall("resend_passcode")
    card_reason = _card_block_reason(lowered)
    if card_reason and "start_card_block" in tool_names:
        return FakeToolCall("start_card_block", {"reason": card_reason})
    if _mentions(lowered, HUMAN_WORDS) and "request_human" in tool_names:
        return FakeToolCall("request_human")
    if _mentions(lowered, ACCOUNT_WORDS) and "collect_verification" in tool_names:
        return FakeToolCall("collect_verification")
    account_call = _account_tool_call(lowered, tool_names)
    if account_call is not None:
        return account_call
    if "outbound_decline" in tool_names:
        return FakeToolCall(
            "outbound_decline", {"topic": "card_block" if "card" in lowered else "other"}
        )
    if "decline_out_of_scope" in tool_names:
        return FakeToolCall("decline_out_of_scope")
    return DEFAULT_REPLY


def _outbound_tool_call(
    text: str, lowered: str, tool_names: Collection[str]
) -> FakeToolCall | None:
    if "answer_right_party" in tool_names and _mentions(lowered, PERSON_WORDS):
        return FakeToolCall("request_human")
    if "answer_right_party" in tool_names:
        answer = next((value for phrase, value in RIGHT_PARTY_PHRASES if phrase in lowered), None)
        return FakeToolCall("answer_right_party", {"answer": answer or "unclear"})
    if "record_contact_request" in tool_names:
        kind = next((value for phrase, value in CONTACT_REQUEST_WORDS if phrase in lowered), None)
        if kind is not None:
            return FakeToolCall("record_contact_request", {"kind": kind})
    if "ask_call_purpose" in tool_names and "why" in lowered:
        return FakeToolCall("ask_call_purpose")
    return _promise_tool_call(text, lowered, tool_names)


def _promise_tool_call(text: str, lowered: str, tool_names: Collection[str]) -> FakeToolCall | None:
    if "propose_promise" not in tool_names:
        return None
    if _mentions(lowered, BAD_TIME_PHRASES):
        return FakeToolCall("decline_to_promise", {"reason": "bad_time"})
    if _mentions(lowered, CANNOT_COMMIT_PHRASES):
        return FakeToolCall("decline_to_promise", {"reason": "cannot_commit"})
    promise = PROMISE.search(text)
    if promise:
        amount = int(promise.group(1).replace(",", ""))
        return FakeToolCall(
            "propose_promise", {"amount_rupees": amount, "promise_date": promise.group(2)}
        )
    spoken_date, amount = SPOKEN_DATE.search(text), AMOUNT.search(text)
    if spoken_date and amount:
        rupees = int(amount.group(1).replace(",", "")) * (1000 if amount.group(2) else 1)
        return FakeToolCall(
            "propose_promise", {"amount_rupees": rupees, "promise_date": spoken_date.group()}
        )
    return None


def _card_block_reason(lowered: str) -> str | None:
    if "card" not in lowered:
        return None
    return next((reason for word, reason in CARD_REASON_WORDS if word in lowered), None)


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
