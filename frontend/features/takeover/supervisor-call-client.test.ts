import { beforeEach, describe, expect, it, vi } from "vitest";
import { prepareSupervisorAudio, type SupervisorCallListeners } from "./supervisor-call-client";
import type { CallEndCause } from "./supervisor-messages";

const player = { play: vi.fn(), stop: vi.fn() };
vi.mock("@/lib/audio/pcm-player", () => ({ createPcmPlayer: () => player }));

class FakeSocket {
  readyState: number = WebSocket.OPEN;
  binaryType = "blob";
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  close = vi.fn(() => {
    this.readyState = WebSocket.CLOSED;
  });
  send = (data: unknown) => {
    this.sent.push(data);
  };
  open() {
    this.onopen?.();
  }
  receive(data: unknown) {
    this.onmessage?.({ data });
  }
  dropFromServer() {
    this.readyState = WebSocket.CLOSED;
    this.onclose?.();
  }
}

function aContext() {
  return { close: vi.fn().mockResolvedValue(undefined) } as unknown as AudioContext & { close: ReturnType<typeof vi.fn> };
}

function listeners() {
  return {
    onConnected: vi.fn<() => void>(),
    onReleased: vi.fn<() => void>(),
    onCallEnded: vi.fn<(cause: CallEndCause) => void>(),
    onDropped: vi.fn<() => void>(),
  } satisfies SupervisorCallListeners;
}

async function connected(options: { withMicrophone?: boolean } = {}) {
  const context = aContext();
  const socket = new FakeSocket();
  const stopMicrophone = vi.fn();
  let sendChunk: (chunk: ArrayBuffer) => void = () => {};
  const startMicrophone = vi.fn(async (_context: AudioContext, onChunk: (chunk: ArrayBuffer) => void) => {
    sendChunk = onChunk;
    return stopMicrophone;
  });
  const audio = await prepareSupervisorAudio({
    createAudioContext: () => context,
    startMicrophone: options.withMicrophone === false ? null : startMicrophone,
  });
  const callListeners = listeners();
  const pending = audio.connect("ws://backend/ws/supervisor-call?ticket=t", () => socket as unknown as WebSocket, callListeners);
  socket.open();
  const handle = await pending;
  return { audio, handle, socket, context, stopMicrophone, startMicrophone, callListeners, sendChunk: (c: ArrayBuffer) => sendChunk(c) };
}

describe("supervisor call client: microphone", () => {
  beforeEach(() => {
    player.play.mockReset();
    player.stop.mockReset();
  });

  it("fails and closes the audio context when the microphone is denied", async () => {
    const context = aContext();
    const denied = new DOMException("denied", "NotAllowedError");

    await expect(
      prepareSupervisorAudio({ createAudioContext: () => context, startMicrophone: vi.fn().mockRejectedValue(denied) }),
    ).rejects.toBe(denied);

    expect(context.close).toHaveBeenCalled();
  });

  it("does not ask for the microphone in test mode", async () => {
    const { startMicrophone } = await connected({ withMicrophone: false });

    expect(startMicrophone).not.toHaveBeenCalled();
  });

  it("sends microphone chunks to the call once the socket is open", async () => {
    const { socket, sendChunk } = await connected();
    const chunk = new ArrayBuffer(640);

    sendChunk(chunk);

    expect(socket.sent).toEqual([chunk]);
  });

  it("does not send microphone chunks after the socket has closed", async () => {
    const { socket, sendChunk } = await connected();
    socket.readyState = WebSocket.CLOSED;

    sendChunk(new ArrayBuffer(640));

    expect(socket.sent).toEqual([]);
  });

  it("switches the microphone off and closes the audio context once, however often it is released", async () => {
    const { audio, stopMicrophone, context } = await connected();

    audio.release();
    audio.release();

    expect(stopMicrophone).toHaveBeenCalledTimes(1);
    expect(context.close).toHaveBeenCalledTimes(1);
  });
});

describe("supervisor call client: connecting", () => {
  it("opens the socket for binary audio and hands back a handle", async () => {
    const { socket, handle } = await connected();

    expect(socket.binaryType).toBe("arraybuffer");
    expect(typeof handle.close).toBe("function");
  });

  it("releases the microphone and rejects when the socket never opens", async () => {
    const context = aContext();
    const socket = new FakeSocket();
    const stopMicrophone = vi.fn();
    const audio = await prepareSupervisorAudio({
      createAudioContext: () => context,
      startMicrophone: vi.fn().mockResolvedValue(stopMicrophone),
    });

    const pending = audio.connect("ws://x", () => socket as unknown as WebSocket, listeners());
    socket.onerror?.();

    await expect(pending).rejects.toThrow("Call connection failed");
    expect(stopMicrophone).toHaveBeenCalled();
    expect(context.close).toHaveBeenCalled();
  });
});

describe("supervisor call client: messages from the call", () => {
  beforeEach(() => {
    player.play.mockReset();
    player.stop.mockReset();
  });

  it("tells the listener when the supervisor is connected and stays on the call", async () => {
    const { socket, callListeners } = await connected();

    socket.receive('{"type":"connected"}');

    expect(callListeners.onConnected).toHaveBeenCalledTimes(1);
    expect(socket.close).not.toHaveBeenCalled();
  });

  it("plays the caller's audio", async () => {
    const { socket } = await connected();
    const audio = new ArrayBuffer(640);

    socket.receive(audio);

    expect(player.play).toHaveBeenCalledWith(audio);
  });

  it("closes everything and reports it when the takeover is released", async () => {
    const { socket, callListeners, stopMicrophone } = await connected();

    socket.receive('{"type":"released"}');

    expect(callListeners.onReleased).toHaveBeenCalledTimes(1);
    expect(socket.close).toHaveBeenCalled();
    expect(stopMicrophone).toHaveBeenCalled();
    expect(player.stop).toHaveBeenCalled();
  });

  it.each(["supervisor_ended", "caller_disconnected", "supervisor_left"] as const)(
    "closes everything and reports the cause when the call ends: %s",
    async (cause) => {
      const { socket, callListeners, stopMicrophone } = await connected();

      socket.receive(JSON.stringify({ type: "call_ended", cause }));

      expect(callListeners.onCallEnded).toHaveBeenCalledWith(cause);
      expect(callListeners.onDropped).not.toHaveBeenCalled();
      expect(stopMicrophone).toHaveBeenCalled();
    },
  );

  it("does not report a drop when the server closes after telling us the call ended", async () => {
    const { socket, callListeners } = await connected();

    socket.receive('{"type":"call_ended","cause":"supervisor_ended"}');
    socket.dropFromServer();

    expect(callListeners.onDropped).not.toHaveBeenCalled();
  });

  it("ignores messages it does not understand", async () => {
    const { socket, callListeners } = await connected();

    socket.receive("garbage");
    socket.receive('{"type":"pong"}');

    expect(socket.close).not.toHaveBeenCalled();
    expect(callListeners.onConnected).not.toHaveBeenCalled();
    expect(callListeners.onCallEnded).not.toHaveBeenCalled();
  });
});

describe("supervisor call client: a dropped connection", () => {
  it("reports a drop once and releases the microphone when the socket closes on its own", async () => {
    const { socket, callListeners, stopMicrophone } = await connected();

    socket.dropFromServer();
    socket.onerror?.();

    expect(callListeners.onDropped).toHaveBeenCalledTimes(1);
    expect(stopMicrophone).toHaveBeenCalled();
  });

  it("reports a drop when the socket errors", async () => {
    const { socket, callListeners } = await connected();

    socket.onerror?.();

    expect(callListeners.onDropped).toHaveBeenCalledTimes(1);
  });

  it("does not report a drop when the supervisor closes the call themselves", async () => {
    const { handle, socket, callListeners } = await connected();

    handle.close();
    socket.dropFromServer();

    expect(callListeners.onDropped).not.toHaveBeenCalled();
    expect(socket.close).toHaveBeenCalledTimes(1);
  });
});

describe("supervisor call client: test mode typing", () => {
  it("sends what the supervisor types as a fake utterance", async () => {
    const { handle, socket } = await connected({ withMicrophone: false });

    handle.sendFakeUtterance("Hello Aarav");

    expect(socket.sent).toEqual([JSON.stringify({ type: "fake_utterance", text: "Hello Aarav" })]);
  });

  it("sends nothing once the socket is closed", async () => {
    const { handle, socket } = await connected({ withMicrophone: false });
    socket.readyState = WebSocket.CLOSED;

    handle.sendFakeUtterance("Hello?");

    expect(socket.sent).toEqual([]);
  });
});
