from datetime import date, timedelta

from callpilot.conversation.promise import (
    AmountInvalid,
    AmountTooHigh,
    DateAndAmountOutOfRange,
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
    overdue_rupees = overdue_paise // PAISE_PER_RUPEE
    is_date_out = not today <= promised_for <= latest
    is_amount_high = amount_rupees > overdue_rupees
    if is_date_out and is_amount_high:
        return DateAndAmountOutOfRange(latest, overdue_rupees)
    if is_date_out:
        return DateOutOfWindow(latest)
    if is_amount_high:
        return AmountTooHigh(overdue_rupees)
    return PromiseOk(is_partial=amount_rupees * PAISE_PER_RUPEE < overdue_paise)
