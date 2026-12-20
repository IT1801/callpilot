import { ApiError } from "@/lib/api";
import type { TakeoverRefusal, TakeoverRefusalCode } from "@/lib/api-schemas";

export const MICROPHONE_DENIED_MESSAGE =
  "Microphone access was blocked, so the takeover didn't start. Allow the microphone in your browser and try again. The escalation is still in the inbox.";
export const AUDIO_CONNECTION_FAILED_MESSAGE =
  "Couldn't connect the call audio, so the takeover was cancelled. The escalation is back in the inbox.";
export const CALLER_LEFT_MESSAGE = "Caller has left the call";

const OTHER_SUPERVISOR = "another supervisor";

const REFUSAL_MESSAGES: Record<Exclude<TakeoverRefusalCode, "already_taken_over">, string> = {
  supervisor_in_takeover: "You're already in a takeover. End that call before accepting another.",
  caller_left: CALLER_LEFT_MESSAGE,
  already_resolved: "This escalation is already resolved.",
  not_your_takeover: "This takeover belongs to another supervisor.",
  undo_window_closed: "The undo window has closed.",
};

export function alreadyTakenOverMessage(takenOverBy: string | null | undefined): string {
  return `Already taken over by ${takenOverBy || OTHER_SUPERVISOR}`;
}

export function readRefusal(error: unknown): TakeoverRefusal | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const body = error.body as Partial<TakeoverRefusal> | null;
  return body?.code ? (body as TakeoverRefusal) : null;
}

export function describeTakeoverFailure(error: unknown, fallback: string): string {
  const refusal = readRefusal(error);
  if (refusal?.code === "already_taken_over") return alreadyTakenOverMessage(refusal.takenOverBy);
  if (refusal) return REFUSAL_MESSAGES[refusal.code] ?? fallback;
  if (error instanceof ApiError && error.status === 404) return "Escalation not found";
  return fallback;
}

export function isCallerLeft(error: unknown): boolean {
  return readRefusal(error)?.code === "caller_left";
}
