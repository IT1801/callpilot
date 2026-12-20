import { describe, expect, it, vi } from "vitest";
import { openSocket } from "./open-socket";

function aSocket() {
  return { binaryType: "blob", onopen: null, onerror: null, onclose: null } as unknown as WebSocket & {
    onopen: () => void;
    onerror: () => void;
    onclose: () => void;
  };
}

describe("opening a socket", () => {
  it("asks for the url it was given", () => {
    const create = vi.fn(() => aSocket());

    void openSocket("ws://backend/ws/x", create);

    expect(create).toHaveBeenCalledWith("ws://backend/ws/x");
  });

  it("receives audio as binary arrays", () => {
    const socket = aSocket();

    void openSocket("ws://x", () => socket);

    expect(socket.binaryType).toBe("arraybuffer");
  });

  it("resolves with the socket once it opens", async () => {
    const socket = aSocket();
    const pending = openSocket("ws://x", () => socket);

    socket.onopen();

    await expect(pending).resolves.toBe(socket);
  });

  it("rejects when the connection fails", async () => {
    const socket = aSocket();
    const pending = openSocket("ws://x", () => socket);

    socket.onerror();

    await expect(pending).rejects.toThrow("Call connection failed");
  });

  it("rejects when the server closes the socket before it opens, as it does for a bad ticket", async () => {
    const socket = aSocket();
    const pending = openSocket("ws://x", () => socket);

    socket.onclose();

    await expect(pending).rejects.toThrow("Call connection closed");
  });
});
