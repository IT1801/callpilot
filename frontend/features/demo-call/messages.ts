import type { CardBlockedAction, Speaker, Tier, TurnAction } from "@/lib/api-schemas";

export type CallStateMessage = { type: "call_state"; tier: Tier; awaitingPasscode: boolean };

export type ServerMessage =
  | { type: "transcript"; speaker: Speaker; text: string; offset_ms: number; action?: TurnAction }
  | { type: "turn_start"; turn_id: number }
  | { type: "pong"; id: number }
  | { type: "clear_audio" }
  | CallStateMessage;

export type ClientMessage =
  | { type: "ping"; id: number }
  | { type: "rtt"; ms: number }
  | { type: "playback_started"; turn_id: number; delay_ms: number }
  | { type: "fake_utterance"; text: string }
  | { type: "dtmf"; digits: string };

const SERVER_MESSAGE_TYPES = ["transcript", "turn_start", "pong", "clear_audio", "call_state"];
const TIERS: Tier[] = ["T0", "T1", "T2"];
const PASSCODE_LENGTH = 6;

export const isPasscode = (digits: string) => new RegExp(`^\\d{${PASSCODE_LENGTH}}$`).test(digits);

function isCallState(message: Record<string, unknown>): boolean {
  return TIERS.includes(message.tier as Tier) && typeof message.awaitingPasscode === "boolean";
}

function isCardBlockedAction(action: unknown): action is CardBlockedAction {
  const candidate = action as Partial<CardBlockedAction> | null;
  return (
    candidate?.kind === "card_blocked" &&
    typeof candidate.reference === "string" &&
    Array.isArray(candidate.cards)
  );
}

function withValidAction<T extends { action?: unknown }>(message: T): T {
  if (message.action === undefined || isCardBlockedAction(message.action)) return message;
  const { action, ...withoutAction } = message;
  void action;
  return withoutAction as T;
}

function isKnownMessage(message: Record<string, unknown> | null): message is Record<string, unknown> {
  if (!message || !SERVER_MESSAGE_TYPES.includes(message.type as string)) return false;
  return message.type !== "call_state" || isCallState(message);
}

export function parseServerMessage(raw: string): ServerMessage | null {
  try {
    const message = JSON.parse(raw);
    if (!isKnownMessage(message)) return null;
    return withValidAction(message) as ServerMessage;
  } catch {
    return null;
  }
}
