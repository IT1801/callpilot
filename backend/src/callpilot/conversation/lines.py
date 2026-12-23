ASK_FOR_BOTH_ITEMS = (
    "I can help once I've verified you. Please tell me your date of birth "
    "and the last 4 digits of your account number."
)
ASK_FOR_DATE_OF_BIRTH = "Thank you. And your date of birth?"
ASK_FOR_LAST_FOUR = "Thank you. And the last 4 digits of your account number?"

REPEAT_BOTH_ITEMS = (
    "Sorry, I couldn't make that out. Could you say your date of birth "
    "and the last 4 digits of your account number again?"
)
REPEAT_DATE_OF_BIRTH = "Sorry, I couldn't make out your date of birth. Could you say it again?"
REPEAT_LAST_FOUR = "Sorry, I couldn't make out the last 4 digits. Could you say them again?"

VERIFIED = "Thank you, you're verified. What would you like to know about your account?"
COULD_NOT_VERIFY = "I'm sorry, I couldn't verify you. I'll connect you to a person now."

CONNECTING_TO_PERSON = "Of course. I'll connect you to a person now."
STILL_CONNECTING = "Thank you for waiting. I'm still connecting you to a person."
CANNOT_HELP_OFFER_PERSON = (
    "I'm sorry, I can't help with that. Would you like me to connect you to a person?"
)

CALLBACK_PROMISE = (
    "I'm sorry, no one is free to take your call right now. "
    "We'll call you back as soon as we can. Thank you for calling Nova Bank. Goodbye."
)

ARE_YOU_STILL_THERE = "Are you still there?"
SILENCE_GOODBYE = "I haven't heard from you, so I'll end the call now. Goodbye."

VERIFY_BEFORE_BLOCKING = (
    "I'm sorry to hear that, and I'll help you with it. First I need to verify you. "
    "Please tell me your date of birth and the last 4 digits of your account number."
)
ASK_CARD_BLOCK_REASON = (
    "Was your card lost, was it stolen, or do you think someone else is using it?"
)
SENDING_PASSCODE = (
    "Thank you, you're verified so far. I'm sending a 6-digit code by text message to your "
    "registered mobile number. Please type it on the keypad when it arrives."
)
OFFER_NEW_CODE = (
    "I'm sorry, your code has expired. Shall I send you a new one? Please say yes or no."
)
SENT_NEW_CODE = (
    "I've sent you a new 6-digit code by text message. The earlier code no longer works. "
    "Please type the new one on the keypad."
)
CODE_EXPIRED_CONNECTING = "I'm sorry, your code has expired. I'll connect you to a person now."
NO_MORE_CODES = (
    "I'm sorry, I can't send another code on this call. I'll connect you to a person now."
)
USE_THE_KEYPAD = "Please don't say the code out loud. Type it on the keypad instead."


def confirm_card_to_block(card: str) -> str:
    return (
        f"Thank you, you're verified. I can see your {card}. "
        "Shall I block it? Please say yes or no."
    )


def confirm_card_to_block_again(card: str, is_plural: bool = False, count: int = 2) -> str:
    if is_plural:
        return (
            f"Sorry, I didn't catch that. Shall I block {every_card_phrase(count)}, "
            f"your {card}? Please say yes or no."
        )
    return f"Sorry, I didn't catch that. Shall I block your {card}? Please say yes or no."


ANYTHING_ELSE = "Is there anything else I can help you with?"
FRAUD_REVIEW_DECLINED = "Okay. Is there anything else I can help you with?"
FRAUD_REVIEW_OFFER = (
    "Since you think someone may be using your card, would you like me to connect you to a "
    "person to look at your recent transactions? Please say yes or no."
)


def card_blocked(
    cards: str, spoken_reference: str, closing: str = ANYTHING_ELSE, is_plural: bool = False
) -> str:
    verb = "are" if is_plural else "is"
    return f"Done. Your {cards} {verb} now blocked. Your reference is {spoken_reference}. {closing}"


def which_card_to_block(cards: str) -> str:
    return (
        f"Thank you, you're verified. You have these active cards: your {cards}. "
        "Which one would you like to block, or shall I block all of them?"
    )


def could_not_match_card(cards: str) -> str:
    return (
        f"I couldn't match that card. Your active cards are your {cards}. "
        "Which one would you like to block, or shall I block all of them?"
    )


def could_not_match_only_card(card: str) -> str:
    return (
        f"I couldn't match that card. Your only active card is your {card}. "
        "Shall I block it? Please say yes or no."
    )


def card_already_blocked(cards: str, is_plural: bool = False) -> str:
    verb = "are" if is_plural else "is"
    return (
        f"Your {cards} {verb} already blocked, so I haven't changed anything. "
        "Would you like to block another card, or is there anything else I can help you with?"
    )


def also_already_blocked(cards: str, is_plural: bool = False) -> str:
    verb = "are" if is_plural else "is"
    return f"Your {cards} {verb} already blocked."


def every_card_phrase(count: int) -> str:
    return "both cards" if count == 2 else f"all {count} cards"


def confirm_chosen_cards(cards: str, is_plural: bool = False, count: int = 2) -> str:
    if is_plural:
        return f"Shall I block {every_card_phrase(count)}, your {cards}? Please say yes or no."
    return f"You want to block your {cards}. Shall I go ahead and block it? Please say yes or no."


def reference_again(spoken_reference: str) -> str:
    return f"Of course. Your reference is {spoken_reference}."


NOTHING_BLOCKED = "Okay, I won't block anything. Is there anything else I can help you with?"
NO_ACTIVE_CARD = (
    "There is no active card on your account to block, so I haven't changed anything. "
    "Would you like me to connect you to a person?"
)
CARD_BLOCK_FAILED = "I'm sorry, I couldn't block the card. I'll connect you to a person now."
