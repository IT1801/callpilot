from datetime import date, timedelta

from callpilot.conversation.promise import (
    AmountInvalid,
    AmountTooHigh,
    DateOutOfWindow,
    PromiseCheck,
    PromiseOk,
)

PROMISE_WINDOW_DAYS = 14
PAISE_PER_RUPEE = 100


def check_promise(
    amount_rupees: int, promised_for: date, overdue_paise: int, today: date
) -> PromiseCheck:
    if amount_rupees < 1:
        return AmountInvalid()
    latest = today + timedelta(days=PROMISE_WINDOW_DAYS)
    if not today <= promised_for <= latest:
        return DateOutOfWindow(latest)
    overdue_rupees = overdue_paise // PAISE_PER_RUPEE
    if amount_rupees > overdue_rupees:
        return AmountTooHigh(overdue_rupees)
    return PromiseOk(is_partial=amount_rupees * PAISE_PER_RUPEE < overdue_paise)
