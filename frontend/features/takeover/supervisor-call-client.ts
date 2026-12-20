import type { StartMicrophone, StopMicrophone } from "@/lib/audio/microphone";
import { openSocket } from "@/lib/audio/open-socket";
import { createPcmPlayer } from "@/lib/audio/pcm-player";
import {
  parseSupervisorMessage,
  type CallEndCause,
  type SupervisorClientMessage,
  type SupervisorServerMessage,
} from "./supervisor-messages";

export type SupervisorAudioDependencies = {
  createAudioContext: () => AudioContext;
  startMicrophone: StartMicrophone | null;
};

export type SupervisorCallListeners = {
  onConnected: () => void;
  onReleased: () => void;
  onCallEnded: (cause: CallEndCause) => void;
  onDropped: () => void;
};

export type SupervisorCallHandle = {
  close: () => void;
  sendFakeUtterance: (text: string) => void;
};

export type SupervisorAudio = {
  connect: (
    socketUrl: string,
    createSocket: (url: string) => WebSocket,
    listeners: SupervisorCallListeners,
  ) => Promise<SupervisorCallHandle>;
  release: () => void;
};

function dispatchServerMessage(message: SupervisorServerMessage, listeners: SupervisorCallListeners) {
  if (message.type === "connected") listeners.onConnected();
  else if (message.type === "released") listeners.onReleased();
  else listeners.onCallEnded(message.cause);
}

function sendJson(socket: WebSocket, message: SupervisorClientMessage) {
  if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

export async function prepareSupervisorAudio(deps: SupervisorAudioDependencies): Promise<SupervisorAudio> {
  const context = deps.createAudioContext();
  let socket: WebSocket | null = null;
  let stopMicrophone: StopMicrophone | null = null;
  let isReleased = false;

  if (deps.startMicrophone) {
    try {
      stopMicrophone = await deps.startMicrophone(context, (chunk) => {
        if (socket?.readyState === WebSocket.OPEN) socket.send(chunk);
      });
    } catch (failure) {
      await context.close();
      throw failure;
    }
  }

  function release() {
    if (isReleased) return;
    isReleased = true;
    stopMicrophone?.();
    stopMicrophone = null;
    void context.close();
  }

  async function connect(
    socketUrl: string,
    createSocket: (url: string) => WebSocket,
    listeners: SupervisorCallListeners,
  ): Promise<SupervisorCallHandle> {
    try {
      socket = await openSocket(socketUrl, createSocket);
    } catch (failure) {
      release();
      throw failure;
    }
    const openedSocket = socket;
    const player = createPcmPlayer(context, () => {});
    let isClosed = false;

    function close() {
      if (isClosed) return;
      isClosed = true;
      player.stop();
      release();
      openedSocket.close();
    }

    function handleDrop() {
      if (isClosed) return;
      close();
      listeners.onDropped();
    }

    openedSocket.onmessage = (event) => {
      if (typeof event.data !== "string") return player.play(event.data);
      const message = parseSupervisorMessage(event.data);
      if (!message) return;
      if (message.type !== "connected") close();
      dispatchServerMessage(message, listeners);
    };
    openedSocket.onclose = handleDrop;
    openedSocket.onerror = handleDrop;

    return { close, sendFakeUtterance: (text) => sendJson(openedSocket, { type: "fake_utterance", text }) };
  }

  return { connect, release };
}
