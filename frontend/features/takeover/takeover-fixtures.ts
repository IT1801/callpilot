import type { TakeoverController } from "./use-takeover";
import { initialTakeoverState, type TakeoverState } from "./takeover-state";

export function aTakeoverController(overrides: Partial<TakeoverController> = {}): TakeoverController {
  return {
    state: { ...initialTakeoverState } satisfies TakeoverState,
    transcriptVersion: 0,
    start: async () => {},
    undo: async () => {},
    endCall: async () => {},
    dismiss: () => {},
    sendFakeUtterance: () => {},
    handleServerEvent: () => {},
    ...overrides,
  };
}
