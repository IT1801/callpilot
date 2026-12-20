"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { apiGet } from "@/lib/api";
import type { DemoConfig, TakeoverStarted } from "@/lib/api-schemas";
import { startMicrophone } from "@/lib/audio/microphone";
import { getCallSocketBaseUrl } from "@/lib/config";
import type { ServerEvent } from "@/lib/use-server-events";
import { acceptEscalation, endTakeoverCall, undoTakeover } from "./takeover-api";
import {
  AUDIO_CONNECTION_FAILED_MESSAGE,
  describeTakeoverFailure,
  isCallerLeft,
  MICROPHONE_DENIED_MESSAGE,
} from "./takeover-failures";
import {
  initialTakeoverState,
  isTakeoverInProgress,
  takeoverReducer,
  type TakeoverAction,
  type TakeoverState,
} from "./takeover-state";
import {
  prepareSupervisorAudio,
  type SupervisorAudio,
  type SupervisorCallHandle,
  type SupervisorCallListeners,
} from "./supervisor-call-client";

const SUPERVISOR_SOCKET_PATH = "/ws/supervisor-call";
const ACCEPT_FAILED_MESSAGE = "Couldn't take over the call. Try again.";
const UNDO_FAILED_MESSAGE = "Couldn't undo the takeover. Try again.";
const END_FAILED_MESSAGE = "Couldn't end the call. Try again.";
const MS_PER_SECOND = 1000;

async function resolveUsesMicrophone(): Promise<boolean> {
  try {
    return !(await apiGet<DemoConfig>("/demo/config")).fakeProviders;
  } catch {
    return true;
  }
}

export type TakeoverController = {
  state: TakeoverState;
  transcriptVersion: number;
  start: (escalationId: string) => Promise<void>;
  undo: () => Promise<void>;
  endCall: () => Promise<void>;
  dismiss: () => void;
  sendFakeUtterance: (text: string) => void;
  handleServerEvent: (event: ServerEvent) => void;
};

function supervisorSocketUrl(audioTicket: string): string {
  return `${getCallSocketBaseUrl()}${SUPERVISOR_SOCKET_PATH}?ticket=${encodeURIComponent(audioTicket)}`;
}

function toAcceptedTakeover(started: TakeoverStarted, usesMicrophone: boolean, nowMs: number) {
  return {
    escalationId: started.escalation.id,
    callId: started.escalation.callId,
    customerName: started.escalation.customerName,
    recordingReminder: started.recordingReminder,
    usesMicrophone,
    startedAtMs: nowMs,
    undoDeadlineMs: nowMs + started.undoSeconds * MS_PER_SECOND,
  };
}

function openSupervisorAudio(usesMicrophone: boolean): Promise<SupervisorAudio> {
  return prepareSupervisorAudio({
    createAudioContext: () => new AudioContext(),
    startMicrophone: usesMicrophone ? startMicrophone : null,
  });
}

function useCallResources() {
  const audioRef = useRef<SupervisorAudio | null>(null);
  const callRef = useRef<SupervisorCallHandle | null>(null);
  const closeAudio = useCallback(() => {
    callRef.current?.close();
    callRef.current = null;
    audioRef.current?.release();
    audioRef.current = null;
  }, []);
  return { audioRef, callRef, closeAudio };
}

function useLatest<T>(value: T) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  }, [value]);
  return ref;
}

export function useTakeover(): TakeoverController {
  const [state, dispatch] = useReducer(takeoverReducer, initialTakeoverState);
  const [transcriptVersion, setTranscriptVersion] = useState(0);
  const { audioRef, callRef, closeAudio } = useCallResources();
  const latestState = useLatest(state);

  const listeners = useCallback(
    (): SupervisorCallListeners => ({
      onConnected: () => dispatch({ type: "connected" }),
      onReleased: () => endWith(closeAudio, dispatch, { type: "released" }),
      onCallEnded: (cause) => endWith(closeAudio, dispatch, { type: "ended", reason: cause }),
      onDropped: () => endWith(closeAudio, dispatch, { type: "ended", reason: "connection_lost" }),
    }),
    [closeAudio],
  );

  const connectAudio = useCallback(
    async (audio: SupervisorAudio, started: TakeoverStarted) => {
      try {
        callRef.current = await audio.connect(
          supervisorSocketUrl(started.audioTicket),
          (url) => new WebSocket(url),
          listeners(),
        );
      } catch {
        audioRef.current = null;
        await undoTakeover(started.escalation.id).catch(() => undefined);
        dispatch({ type: "connectionFailed", message: AUDIO_CONNECTION_FAILED_MESSAGE });
      }
    },
    [audioRef, callRef, listeners],
  );

  const start = useCallback(
    async (escalationId: string) => {
      dispatch({ type: "begin", escalationId });
      const usesMicrophone = await resolveUsesMicrophone();
      const audio = await openAudioOrReport(usesMicrophone, escalationId, dispatch);
      if (!audio) return;
      const started = await acceptOrReport(escalationId, audio, dispatch);
      if (!started) return;
      audioRef.current = audio;
      dispatch({ type: "accepted", takeover: toAcceptedTakeover(started, usesMicrophone, Date.now()) });
      await connectAudio(audio, started);
    },
    [audioRef, connectAudio],
  );

  const reportActionFailure = useCallback(
    (failure: unknown, fallback: string) => {
      if (isCallerLeft(failure)) endWith(closeAudio, dispatch, { type: "ended", reason: "caller_disconnected" });
      else dispatch({ type: "actionFailed", message: describeTakeoverFailure(failure, fallback) });
    },
    [closeAudio],
  );

  const undo = useCallback(async () => {
    const active = latestState.current.active;
    if (!active) return;
    try {
      await undoTakeover(active.escalationId);
    } catch (failure) {
      return reportActionFailure(failure, UNDO_FAILED_MESSAGE);
    }
    endWith(closeAudio, dispatch, { type: "released" });
  }, [closeAudio, latestState, reportActionFailure]);

  const endCall = useCallback(async () => {
    const active = latestState.current.active;
    if (!active) return;
    dispatch({ type: "ending" });
    try {
      await endTakeoverCall(active.escalationId);
    } catch (failure) {
      return reportActionFailure(failure, END_FAILED_MESSAGE);
    }
    endWith(closeAudio, dispatch, { type: "ended", reason: "supervisor_ended" });
  }, [closeAudio, latestState, reportActionFailure]);

  const handleServerEvent = useCallback(
    (event: ServerEvent) => {
      const isActiveCall = event.callId === latestState.current.active?.callId;
      if (isActiveCall && (event.type === "turn.added" || event.type === "call.updated")) {
        setTranscriptVersion((version) => version + 1);
      }
    },
    [latestState],
  );

  useEndCallOnUnmount(latestState, closeAudio);
  useWarnBeforeLeavingLiveCall(isTakeoverInProgress(state));

  return {
    state,
    transcriptVersion,
    start,
    undo,
    endCall,
    dismiss: () => dispatch({ type: "dismissed" }),
    sendFakeUtterance: (text) => callRef.current?.sendFakeUtterance(text),
    handleServerEvent,
  };
}

function endWith(closeAudio: () => void, dispatch: (action: TakeoverAction) => void, action: TakeoverAction) {
  closeAudio();
  dispatch(action);
}

async function openAudioOrReport(
  usesMicrophone: boolean,
  escalationId: string,
  dispatch: (action: TakeoverAction) => void,
): Promise<SupervisorAudio | null> {
  try {
    return await openSupervisorAudio(usesMicrophone);
  } catch {
    dispatch({ type: "startFailed", escalationId, message: MICROPHONE_DENIED_MESSAGE });
    return null;
  }
}

async function acceptOrReport(
  escalationId: string,
  audio: SupervisorAudio,
  dispatch: (action: TakeoverAction) => void,
): Promise<TakeoverStarted | null> {
  try {
    return await acceptEscalation(escalationId);
  } catch (failure) {
    audio.release();
    const message = describeTakeoverFailure(failure, ACCEPT_FAILED_MESSAGE);
    dispatch({ type: "startFailed", escalationId, message });
    return null;
  }
}

function useEndCallOnUnmount(latestState: { current: TakeoverState }, closeAudio: () => void) {
  useEffect(
    () => () => {
      const active = latestState.current.active;
      const isLive = active !== null && active.stage === "live";
      if (!isLive) return closeAudio();
      void endTakeoverCall(active.escalationId)
        .catch(() => undefined)
        .finally(closeAudio);
    },
    [latestState, closeAudio],
  );
}

function useWarnBeforeLeavingLiveCall(isInProgress: boolean) {
  useEffect(() => {
    if (!isInProgress) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isInProgress]);
}
