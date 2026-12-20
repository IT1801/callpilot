export type CallEndCause = "supervisor_ended" | "caller_disconnected" | "supervisor_left";

export type SupervisorServerMessage =
  | { type: "connected" }
  | { type: "released" }
  | { type: "call_ended"; cause: CallEndCause };

export type SupervisorClientMessage = { type: "fake_utterance"; text: string };

const CALL_END_CAUSES: string[] = ["supervisor_ended", "caller_disconnected", "supervisor_left"];

export function parseSupervisorMessage(raw: string): SupervisorServerMessage | null {
  try {
    const message = JSON.parse(raw);
    if (message?.type === "connected" || message?.type === "released") return { type: message.type };
    if (message?.type === "call_ended" && CALL_END_CAUSES.includes(message.cause)) {
      return { type: "call_ended", cause: message.cause };
    }
    return null;
  } catch {
    return null;
  }
}
