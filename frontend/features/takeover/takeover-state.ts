import type { CallEndCause } from "./supervisor-messages";

export type EndReason = CallEndCause | "connection_lost";

export type ActiveTakeover = {
  escalationId: string;
  callId: string;
  customerName: string;
  recordingReminder: boolean;
  usesMicrophone: boolean;
  startedAtMs: number;
  undoDeadlineMs: number;
  stage: "connecting" | "live" | "ended";
  endReason: EndReason | null;
  isEnding: boolean;
  actionError: string | null;
};

export type Announcement = { id: number; text: string };

export type TakeoverState = {
  startingEscalationId: string | null;
  active: ActiveTakeover | null;
  startFailure: { escalationId: string; message: string } | null;
  returnedEscalationId: string | null;
  announcement: Announcement | null;
};

export type AcceptedTakeover = Pick<
  ActiveTakeover,
  "escalationId" | "callId" | "customerName" | "recordingReminder" | "usesMicrophone" | "startedAtMs" | "undoDeadlineMs"
>;

export type TakeoverAction =
  | { type: "begin"; escalationId: string }
  | { type: "startFailed"; escalationId: string; message: string }
  | { type: "accepted"; takeover: AcceptedTakeover }
  | { type: "connected" }
  | { type: "ending" }
  | { type: "ended"; reason: EndReason }
  | { type: "released" }
  | { type: "connectionFailed"; message: string }
  | { type: "actionFailed"; message: string }
  | { type: "dismissed" };

export const initialTakeoverState: TakeoverState = {
  startingEscalationId: null,
  active: null,
  startFailure: null,
  returnedEscalationId: null,
  announcement: null,
};

const END_ANNOUNCEMENTS: Record<EndReason, string> = {
  supervisor_ended: "Call ended. The escalation is resolved.",
  supervisor_left: "Call ended.",
  caller_disconnected: "Caller disconnected. The call has ended.",
  connection_lost: "Call audio connection was lost. The call has ended.",
};

export function isTakeoverInProgress(state: TakeoverState): boolean {
  return state.active !== null && state.active.stage !== "ended";
}

function announce(state: TakeoverState, text: string): Announcement {
  return { id: (state.announcement?.id ?? 0) + 1, text };
}

function updateActive(state: TakeoverState, changes: Partial<ActiveTakeover>): TakeoverState {
  return state.active ? { ...state, active: { ...state.active, ...changes } } : state;
}

function markEnded(state: TakeoverState, reason: EndReason): TakeoverState {
  if (!state.active || state.active.stage === "ended") return state;
  const ended = updateActive(state, { stage: "ended", endReason: reason, isEnding: false });
  return { ...ended, announcement: announce(state, END_ANNOUNCEMENTS[reason]) };
}

function markReturnedToInbox(state: TakeoverState): TakeoverState {
  if (!state.active || state.active.stage === "ended") return state;
  return {
    ...state,
    active: null,
    returnedEscalationId: state.active.escalationId,
    announcement: announce(state, "Takeover undone. The escalation is back in the inbox."),
  };
}

function markConnected(state: TakeoverState): TakeoverState {
  if (state.active?.stage !== "connecting") return state;
  const live = updateActive(state, { stage: "live" });
  const undoSeconds = Math.round((state.active.undoDeadlineMs - state.active.startedAtMs) / 1000);
  const text = `Takeover started with ${state.active.customerName}. You are now connected to the caller. Undo available for ${undoSeconds} seconds.`;
  return { ...live, announcement: announce(state, text) };
}

function markConnectionFailed(state: TakeoverState, message: string): TakeoverState {
  if (!state.active) return state;
  const escalationId = state.active.escalationId;
  return {
    ...state,
    active: null,
    returnedEscalationId: escalationId,
    startFailure: { escalationId, message },
  };
}

export function takeoverReducer(state: TakeoverState, action: TakeoverAction): TakeoverState {
  switch (action.type) {
    case "begin": {
      const keptActive = state.active?.stage === "ended" ? null : state.active;
      return { ...state, active: keptActive, startingEscalationId: action.escalationId, startFailure: null, returnedEscalationId: null };
    }
    case "startFailed":
      return {
        ...state,
        startingEscalationId: null,
        startFailure: { escalationId: action.escalationId, message: action.message },
      };
    case "accepted":
      return {
        ...state,
        startingEscalationId: null,
        active: { ...action.takeover, stage: "connecting", endReason: null, isEnding: false, actionError: null },
      };
    case "connected":
      return markConnected(state);
    case "ending":
      return updateActive(state, { isEnding: true, actionError: null });
    case "ended":
      return markEnded(state, action.reason);
    case "released":
      return markReturnedToInbox(state);
    case "connectionFailed":
      return markConnectionFailed(state, action.message);
    case "actionFailed":
      return updateActive(state, { isEnding: false, actionError: action.message });
    case "dismissed":
      return { ...state, active: null };
  }
}
