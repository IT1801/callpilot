import { apiPost } from "@/lib/api";
import type { EscalationOutcome, TakeoverStarted } from "@/lib/api-schemas";

export const acceptEscalation = (escalationId: string) =>
  apiPost<TakeoverStarted>(`/escalations/${escalationId}/accept`);

export const undoTakeover = (escalationId: string) =>
  apiPost<EscalationOutcome>(`/escalations/${escalationId}/undo`);

export const endTakeoverCall = (escalationId: string) =>
  apiPost<EscalationOutcome>(`/escalations/${escalationId}/end-call`);
