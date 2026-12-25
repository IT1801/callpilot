from callpilot.conversation.answers import format_date
from callpilot.conversation.outbound_lines import rupees_label
from callpilot.conversation.promise import PromiseRequest
from callpilot.conversation.prompts import VOICE_STYLE
from callpilot.conversation.states import CallState

NEUTRAL_RULES = (
    "You do not know why the bank is calling and you may not say or guess why. If the caller "
    "asks, say you can share that once you have confirmed who you are speaking with. Never "
    "mention money, accounts or any account detail. Never repeat a date of birth or digits "
    "back. When the caller asks to speak to a person, call request_human. "
)


def _before_verification_prompt(first_name: str) -> str:
    return (
        VOICE_STYLE
        + f"You are calling {first_name} on behalf of Nova Bank. "
        + NEUTRAL_RULES
        + "For anything you cannot do, call outbound_decline."
    )


def _right_party_prompt(first_name: str) -> str:
    return (
        VOICE_STYLE
        + f"You have just asked whoever answered whether you are speaking with {first_name}. "
        + NEUTRAL_RULES
        + "Judge their answer and call answer_right_party with it: it_is_me only when they say "
        "they are that person, not_available when that person is not there, third_party when "
        "someone else answered, wrong_number when they do not know that person, asks_why when "
        "they ask why you are calling, and unclear when you cannot tell. Say nothing else."
    )


def _collecting_prompt(first_name: str) -> str:
    return (
        VOICE_STYLE
        + f"You are speaking with {first_name}, who is not verified yet. "
        + NEUTRAL_RULES
        + "When the caller gives their date of birth or the last 4 digits of their account "
        "number, call collect_verification with whatever they clearly said. For anything else "
        "call outbound_decline."
    )


def _awaiting_passcode_prompt(first_name: str) -> str:
    return (
        VOICE_STYLE
        + f"You are speaking with {first_name}. A one-time passcode was sent to them by text "
        "message and they must type it on the keypad on their screen. Never ask them to say "
        "the code and never repeat any digits. If they ask what to do, tell them to type the "
        "code on the keypad. When they say the code did not arrive, or ask you to send it "
        "again, call resend_passcode. " + NEUTRAL_RULES + "For anything else call outbound_decline."
    )


def _verified_prompt(first_name: str, promise: PromiseRequest | None) -> str:
    return (
        VOICE_STYLE
        + f"You are speaking with {first_name}, who is fully verified. "
        + _overdue_facts(promise)
        + "The system has already told them this and asked when they can pay, so do not read it "
        "out again. Be neutral and respectful. Never threaten, shame or pressure, and never "
        "mention legal action, the police, family or an employer. When the caller clearly says "
        "how much they will pay and when, call propose_promise with the whole rupees and the "
        "date as YYYY-MM-DD, working out 'the full amount' and days like 'next Friday' from "
        "the facts above. Never record anything yourself. For their balance, recent "
        "transactions or next EMI due date, use the tools. When the caller asks to speak to a "
        "person, call request_human. For anything else call outbound_decline."
    )


def _overdue_facts(promise: PromiseRequest | None) -> str:
    if promise is None:
        return ""
    today = f"{promise.today:%A}, {format_date(promise.today)}"
    amount = rupees_label(promise.facts.overdue_paise)
    return f"Their overdue amount is {amount}. Today is {today} (IST). "


def outbound_system_prompt_for(
    state: CallState, first_name: str, promise: PromiseRequest | None
) -> str:
    if state is CallState.RIGHT_PARTY_CHECK:
        return _right_party_prompt(first_name)
    if state is CallState.COLLECTING_VERIFICATION:
        return _collecting_prompt(first_name)
    if state is CallState.AWAITING_PASSCODE:
        return _awaiting_passcode_prompt(first_name)
    if state is CallState.T2_VERIFIED:
        return _verified_prompt(first_name, promise)
    return _before_verification_prompt(first_name)
