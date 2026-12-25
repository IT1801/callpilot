from datetime import date

from callpilot.conversation.answers import PAISE_PER_RUPEE, format_date, format_rupees

NOT_AVAILABLE_GOODBYE = "Thank you, we'll try another time."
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
