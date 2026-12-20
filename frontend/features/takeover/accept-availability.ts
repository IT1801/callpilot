import type { EscalationDetail } from "@/lib/api-schemas";
import { alreadyTakenOverMessage, CALLER_LEFT_MESSAGE } from "./takeover-failures";

export type AcceptAvailability = { canAccept: boolean; reason: string | null };

export type AcceptContext = {
  startingEscalationId: string | null;
  isInTakeover: boolean;
};

const BLOCKED = (reason: string): AcceptAvailability => ({ canAccept: false, reason });

export function getAcceptAvailability(
  escalation: Pick<EscalationDetail, "status" | "takenOverBy">,
  context: AcceptContext,
): AcceptAvailability {
  if (escalation.status === "callback_needed") return BLOCKED(CALLER_LEFT_MESSAGE);
  if (escalation.status === "resolved") return BLOCKED("This escalation is already resolved.");
  if (escalation.status === "taken_over") return BLOCKED(alreadyTakenOverMessage(escalation.takenOverBy));
  if (context.isInTakeover) {
    return BLOCKED("You're already in a takeover. End that call before accepting another.");
  }
  if (context.startingEscalationId) return BLOCKED("Starting the takeover…");
  return { canAccept: true, reason: null };
}
