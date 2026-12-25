from collections.abc import Sequence

from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail

NotedOutcome = tuple[AttemptOutcome, OutcomeDetail | None]

FINAL_OUTCOMES = (AttemptOutcome.PROMISE_TO_PAY, AttemptOutcome.OPTED_OUT)
WEAK_DETAILS = (OutcomeDetail.HANDED_TO_PERSON, OutcomeDetail.BORROWER_HUNG_UP)
WRONG_NUMBER: NotedOutcome = (AttemptOutcome.CONNECTED, OutcomeDetail.WRONG_NUMBER)


def settle(noted: Sequence[NotedOutcome]) -> NotedOutcome:
    final = _final_outcome(noted)
    if final is not None:
        return final
    for outcome, detail in noted:
        if detail is not None and detail not in WEAK_DETAILS:
            return outcome, detail
    if any(detail is OutcomeDetail.HANDED_TO_PERSON for _, detail in noted):
        return AttemptOutcome.CONNECTED, OutcomeDetail.HANDED_TO_PERSON
    return AttemptOutcome.CONNECTED, OutcomeDetail.BORROWER_HUNG_UP


def _final_outcome(noted: Sequence[NotedOutcome]) -> NotedOutcome | None:
    for final in FINAL_OUTCOMES:
        if any(outcome is final for outcome, _ in noted):
            return final, None
    return WRONG_NUMBER if WRONG_NUMBER in noted else None
