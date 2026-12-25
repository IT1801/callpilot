const OUTCOME_LABELS: Record<string, string> = {
  connected: "Connected",
  no_answer: "No answer",
  failed: "Failed",
  opted_out: "Opted out",
  promise_to_pay: "Promise to pay",
};

const DETAIL_LABELS: Record<string, string> = {
  not_available: "Not available",
  wrong_number: "Wrong number",
  consent_refused: "Consent refused",
  verification_failed: "Verification failed",
  no_promise: "No promise made",
  handed_to_person: "Handed to a person",
  borrower_hung_up: "Borrower hung up",
};

export const NOT_CALLED_LABEL = "Not called yet";

export function outcomeLabel(outcome: string): string {
  return OUTCOME_LABELS[outcome] ?? outcome;
}

export function detailLabel(detail: string): string {
  return DETAIL_LABELS[detail] ?? detail;
}
