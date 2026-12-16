import type { Speaker } from "@/lib/api-schemas";

export type ServerMessage =
  | { type: "transcript"; speaker: Speaker; text: string; offset_ms: number }
  | { type: "turn_start"; turn_id: number }
  | { type: "pong"; id: number }
  | { type: "clear_audio" };

export type ClientMessage =
  | { type: "ping"; id: number }
  | { type: "rtt"; ms: number }
  | { type: "playback_started"; turn_id: number; delay_ms: number }
  | { type: "fake_utterance"; text: string };

const SERVER_MESSAGE_TYPES = ["transcript", "turn_start", "pong", "clear_audio"];

export function parseServerMessage(raw: string): ServerMessage | null {
  try {
    const message = JSON.parse(raw);
    return SERVER_MESSAGE_TYPES.includes(message?.type) ? (message as ServerMessage) : null;
  } catch {
    return null;
  }
}
