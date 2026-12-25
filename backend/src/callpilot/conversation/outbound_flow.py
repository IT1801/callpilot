from callpilot.conversation.outbound import AttemptOutcome, CampaignLink, OutcomeDetail
from callpilot.conversation.session import CallSession
from callpilot.escalation.models import EscalationReason

DETAIL_BY_ESCALATION_REASON = {
    EscalationReason.CONSENT_REFUSED: OutcomeDetail.CONSENT_REFUSED,
    EscalationReason.VERIFICATION_FAILED: OutcomeDetail.VERIFICATION_FAILED,
}


class OutboundFlow:
    """Settles an outbound call's attempt once the call is over."""

    def __init__(self, session: CallSession, link: CampaignLink):
        self._session = session
        self._link = link

    def settle(self) -> None:
        reason = self._session.escalation_reason
        if reason is not None:
            detail = DETAIL_BY_ESCALATION_REASON.get(reason, OutcomeDetail.HANDED_TO_PERSON)
            self._link.note_outcome(AttemptOutcome.CONNECTED, detail)
        self._link.call_ended()
