import type { ClientMessage } from "./messages";

const MAX_EARLY_PLAYBACK_AGE_MS = 1000;

type EarlyPlayback = { delayMs: number; recordedAtMs: number };

export type PlaybackReporter = {
  onTurnStart: (turnId: number) => void;
  onPlaybackStart: (delayMs: number) => void;
};

export function createPlaybackReporter(
  send: (message: ClientMessage) => void,
  nowMs: () => number = () => performance.now(),
): PlaybackReporter {
  let pendingTurnId: number | null = null;
  let earlyPlayback: EarlyPlayback | null = null;

  function report(turnId: number, delayMs: number) {
    send({ type: "playback_started", turn_id: turnId, delay_ms: delayMs });
    pendingTurnId = null;
  }

  function onPlaybackStart(delayMs: number) {
    if (pendingTurnId === null) {
      earlyPlayback = { delayMs, recordedAtMs: nowMs() };
      return;
    }
    report(pendingTurnId, delayMs);
  }

  function onTurnStart(turnId: number) {
    pendingTurnId = turnId;
    const early = earlyPlayback;
    earlyPlayback = null;
    if (early && nowMs() - early.recordedAtMs < MAX_EARLY_PLAYBACK_AGE_MS) {
      report(turnId, early.delayMs);
    }
  }

  return { onTurnStart, onPlaybackStart };
}
