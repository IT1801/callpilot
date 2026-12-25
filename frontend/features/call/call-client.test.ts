import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connectDemoCall, type DemoCallDependencies } from "./demo-call-client";

class FakeSocket {
  readyState: number = WebSocket.OPEN;
  sent: string[] = [];
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  send = (payload: string) => void this.sent.push(payload);
  close = vi.fn();
  receive = (message: object) => this.onmessage?.({ data: JSON.stringify(message) });
  sentMessages = () => this.sent.map((payload) => JSON.parse(payload));
}

let socket: FakeSocket;

vi.mock("@/lib/audio/open-socket", () => ({ openSocket: async () => socket }));
vi.mock("@/lib/audio/pcm-player", () => ({ createPcmPlayer: () => ({ play: vi.fn(), stop: vi.fn() }) }));

async function connect(overrides: Partial<DemoCallDependencies> = {}) {
  const deps: DemoCallDependencies = {
    socketUrl: "ws://test",
    createSocket: () => socket as unknown as WebSocket,
    createAudioContext: () => ({ close: vi.fn() }) as unknown as AudioContext,
    startMicrophone: null,
    onTranscript: vi.fn(),
    onCallState: vi.fn(),
    onClosed: vi.fn(),
    ...overrides,
  };
  const handle = await connectDemoCall(deps);
  const dtmfSent = () => socket.sentMessages().filter((message) => message.type === "dtmf");
  return { handle, deps, dtmfSent };
}

describe("demo call client", () => {
  beforeEach(() => {
    socket = new FakeSocket();
  });
  afterEach(() => vi.useRealTimers());

  describe("sending the passcode", () => {
    it("sends a 6-digit code as a dtmf message", async () => {
      const { handle, dtmfSent } = await connect();

      handle.sendDtmf("482915");

      expect(dtmfSent()).toEqual([{ type: "dtmf", digits: "482915" }]);
    });

    it("keeps leading zeros", async () => {
      const { handle, dtmfSent } = await connect();

      handle.sendDtmf("000123");

      expect(dtmfSent()).toEqual([{ type: "dtmf", digits: "000123" }]);
    });

    it.each(["", "12345", "1234567", "12345a", "12 456", "١٢٣٤٥٦", "123456\n", " 123456"])(
      "refuses to send %j",
      async (digits) => {
        const { handle, dtmfSent } = await connect();

        handle.sendDtmf(digits);

        expect(dtmfSent()).toEqual([]);
      },
    );

    it("sends nothing once the socket is no longer open", async () => {
      const { handle, dtmfSent } = await connect();
      socket.readyState = WebSocket.CLOSED;

      handle.sendDtmf("482915");

      expect(dtmfSent()).toEqual([]);
    });
  });

  describe("call state from the server", () => {
    it("passes the tier and awaitingPasscode to the screen", async () => {
      const { deps } = await connect();

      socket.receive({ type: "call_state", tier: "T1", awaitingPasscode: true });

      expect(deps.onCallState).toHaveBeenCalledExactlyOnceWith({ tier: "T1", awaitingPasscode: true });
    });

    it("ignores a call_state with an invalid tier", async () => {
      const { deps } = await connect();

      socket.receive({ type: "call_state", tier: "T9", awaitingPasscode: true });

      expect(deps.onCallState).not.toHaveBeenCalled();
    });

    it("ignores a call_state whose awaitingPasscode is not a boolean", async () => {
      const { deps } = await connect();

      socket.receive({ type: "call_state", tier: "T1", awaitingPasscode: "yes" });

      expect(deps.onCallState).not.toHaveBeenCalled();
    });

    it("does not mistake call_state for a transcript line", async () => {
      const { deps } = await connect();

      socket.receive({ type: "call_state", tier: "T2", awaitingPasscode: false });

      expect(deps.onTranscript).not.toHaveBeenCalled();
    });
  });

  describe("transcript actions", () => {
    const action = { kind: "card_blocked", reference: "REF-YRSMHQ2A", cards: [{ type: "debit", lastFour: "6183" }] };

    it("hands the card_blocked action to the transcript with its line", async () => {
      const { deps } = await connect();

      socket.receive({ type: "transcript", speaker: "ai", text: "Blocked.", offset_ms: 900, action });

      expect(deps.onTranscript).toHaveBeenCalledExactlyOnceWith({ speaker: "ai", text: "Blocked.", offsetMs: 900, action });
    });

    it("keeps the line when the action is unknown", async () => {
      const { deps } = await connect();

      socket.receive({ type: "transcript", speaker: "ai", text: "Blocked.", offset_ms: 900, action: { kind: "mystery" } });

      expect(deps.onTranscript).toHaveBeenCalledExactlyOnceWith({
        speaker: "ai",
        text: "Blocked.",
        offsetMs: 900,
        action: undefined,
      });
    });
  });
});
