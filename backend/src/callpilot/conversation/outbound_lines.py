from datetime import date

from callpilot.conversation.answers import PAISE_PER_RUPEE, format_date, format_rupees
from callpilot.conversation.outbound import ContactRequestKind

NOT_AVAILABLE_GOODBYE = "Thank you, we'll try another time."
WRONG_NUMBER_APOLOGY = "I'm sorry for the mix-up. Goodbye."
NO_PROMISE_OFFER_PERSON = (
    "I'm sorry, I couldn't take a promise with those details. "
    "Would you like me to connect you to a person?"
)
CARD_BLOCK_CALL_THE_BANK = (
    "I'm sorry, I can't block a card on this call. You can call Nova Bank to block a card. "
    "Would you like me to connect you to a person?"
)
PROMISE_ALREADY_RECORDED = "Your promise is already noted. Thank you, and goodbye."
PROMISE_NOT_RECORDED = (
    "I'm sorry, I couldn't record that promise. Thank you for your time, and goodbye."
)


def may_i_speak_with(first_name: str) -> str:
    return f"Thank you. May I speak with {first_name}?"


BAD_TIME_GOODBYE = "I'm sorry for the trouble. We'll try another time. Goodbye."
ASK_AMOUNT_AND_DATE_AGAIN = "Sorry, I didn't get that. How much will you pay, and on what date?"
READBACK_REFUSED_ASK_AGAIN = "No problem. How much will you pay, and on what date?"


def date_out_of_window(latest: date) -> str:
    return (
        f"I can only take a promise for a date up to {format_date(latest)}. "
        "On which date, from today up to then, will you pay?"
    )


def amount_above_overdue(overdue_rupees: int) -> str:
    amount = rupees_label(overdue_rupees * PAISE_PER_RUPEE)
    return (
        f"The overdue amount is {amount}, so I can't take a promise for more than that. "
        "How much will you pay?"
    )


def date_and_amount_out_of_range(latest: date, overdue_rupees: int) -> str:
    amount = rupees_label(overdue_rupees * PAISE_PER_RUPEE)
    return (
        f"I can only take a promise for a date up to {format_date(latest)}, and the overdue "
        f"amount is {amount}, so I can't take more than that. "
        "How much will you pay, and on what date?"
    )


DISPUTE_NOTED = "I've noted your dispute. A person will review it."
STOP_CALLING_NOTED = "I've noted that. You won't receive more reminder calls."
PERSON_NOW_OR_CALLBACK = (
    "Would you like me to connect you to a person now, or would you prefer a callback?"
)
CALLBACK_ARRANGED = "Okay. I'll arrange for a person to call you back."
CALLBACK_GOODBYE = "Thank you for your time. Goodbye."


def contact_request_reply(kind: ContactRequestKind) -> str:
    noted = DISPUTE_NOTED if kind is ContactRequestKind.DISPUTE else STOP_CALLING_NOTED
    return f"{noted} {PERSON_NOW_OR_CALLBACK}"


def share_once_confirmed(first_name: str) -> str:
    return f"I can share that once I've confirmed I'm speaking with {first_name}."


def ask_right_party_again(first_name: str) -> str:
    return f"Sorry, I didn't catch that. Am I speaking with {first_name}?"


def rupees_label(paise: int) -> str:
    return format_rupees(paise).removesuffix(".00")


def overdue_statement(overdue_paise: int, overdue_since: date) -> str:
    return (
        f"Our records show an overdue amount of {rupees_label(overdue_paise)} on your Nova Bank "
        f"loan, outstanding since {format_date(overdue_since)}. "
        "Would you be able to make a payment, and when?"
    )


def promise_read_back(amount_rupees: int, promised_for: date) -> str:
    return (
        f"Just to confirm: you will pay {rupees_label(amount_rupees * PAISE_PER_RUPEE)} "
        f"on {format_date(promised_for)}. Is that right? Please say yes or no."
    )


def promise_read_back_again(amount_rupees: int, promised_for: date) -> str:
    return f"Sorry, I didn't catch that. {promise_read_back(amount_rupees, promised_for)}"


def promise_thanks(amount_rupees: int, promised_for: date) -> str:
    return (
        f"Thank you. I've noted that you will pay {rupees_label(amount_rupees * PAISE_PER_RUPEE)} "
        f"on {format_date(promised_for)}. Goodbye."
    )
