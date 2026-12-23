import { openSocket } from "@/lib/audio/open-socket";
import { createPcmPlayer } from "@/lib/audio/pcm-player";
import type { StopMicrophone } from "@/lib/audio/microphone";
import type { TranscriptLine } from "@/components/transcript";
import { isPasscode, parseServerMessage, type CallStateMessage, type ClientMessage, type ServerMessage } from "./messages";
import { createPlaybackReporter } from "./playback-reporter";

const PING_INTERVAL_MS = 2000;

export type DemoCallDependencies = {
  socketUrl: string;
  createSocket: (url: string) => WebSocket;
  createAudioContext: () => AudioContext;
  startMicrophone: ((context: AudioContext, onChunk: (chunk: ArrayBuffer) => void) => Promise<StopMicrophone>) | null;
  onTranscript: (line: TranscriptLine) => void;
  onCallState: (state: Pick<CallStateMessage, "tier" | "awaitingPasscode">) => void;
  onClosed: () => void;
};

export type DemoCallHandle = {
  hangUp: () => void;
  sendFakeUtterance: (text: string) => void;
  sendDtmf: (digits: string) => void;
};

function sender(socket: WebSocket) {
  return (message: ClientMessage) => {
    if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  };
}

function startPinging(send: (message: ClientMessage) => void) {
  const sentAt = new Map<number, number>();
  let nextId = 1;
  const timer = setInterval(() => {
    sentAt.set(nextId, performance.now());
    send({ type: "ping", id: nextId++ });
  }, PING_INTERVAL_MS);

  return {
    recordPong(id: number) {
      const startedAt = sentAt.get(id);
      if (startedAt === undefined) return;
      sentAt.delete(id);
      send({ type: "rtt", ms: performance.now() - startedAt });
    },
    stop: () => clearInterval(timer),
  };
}

export async function connectDemoCall(deps: DemoCallDependencies): Promise<DemoCallHandle> {
  const context = deps.createAudioContext();
  let stopMicrophone: StopMicrophone | null = null;
  let isClosed = false;
  let socket: WebSocket;
  try {
    socket = await openSocket(deps.socketUrl, deps.createSocket);
  } catch (failure) {
    await context.close();
    throw failure;
  }

  const send = sender(socket);
  const reporter = createPlaybackReporter(send);
  const player = createPcmPlayer(context, reporter.onPlaybackStart);
  const pinger = startPinging(send);

  function handleServerMessage(message: ServerMessage) {
    if (message.type === "transcript") {
      deps.onTranscript({
        speaker: message.speaker,
        text: message.text,
        offsetMs: message.offset_ms,
        action: message.action,
      });
    } else if (message.type === "call_state") {
      deps.onCallState({ tier: message.tier, awaitingPasscode: message.awaitingPasscode });
    } else if (message.type === "turn_start") reporter.onTurnStart(message.turn_id);
    else if (message.type === "clear_audio") player.stop();
    else pinger.recordPong(message.id);
  }

  function shutDown() {
    if (isClosed) return;
    isClosed = true;
    pinger.stop();
    player.stop();
    stopMicrophone?.();
    void context.close();
    deps.onClosed();
  }

  socket.onmessage = (event) => {
    if (typeof event.data !== "string") return player.play(event.data);
    const message = parseServerMessage(event.data);
    if (message) handleServerMessage(message);
  };
  socket.onclose = shutDown;
  socket.onerror = shutDown;

  if (deps.startMicrophone) {
    try {
      stopMicrophone = await deps.startMicrophone(context, (chunk) => {
        if (socket.readyState === WebSocket.OPEN) socket.send(chunk);
      });
    } catch (failure) {
      socket.close();
      shutDown();
      throw failure;
    }
  }

  return {
    hangUp: () => {
      socket.close();
      shutDown();
    },
    sendFakeUtterance: (text) => send({ type: "fake_utterance", text }),
    sendDtmf: (digits) => {
      if (isPasscode(digits)) send({ type: "dtmf", digits });
    },
  };
}
