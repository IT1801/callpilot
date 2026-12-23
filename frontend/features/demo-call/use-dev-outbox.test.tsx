import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiGet } from "@/lib/api";
import type { OutboxMessage } from "@/lib/api-schemas";
import { useDevOutbox } from "./use-dev-outbox";

vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), apiGet: vi.fn() }));

const POLL_MS = 2000;
const apiGetMock = vi.mocked(apiGet);

const text = (id: number, body = `code ${id}`): OutboxMessage => ({
  id,
  toMaskedPhone: "+91 ••••• 55678",
  body,
  sentAt: "2026-12-22T09:45:30Z",
});

const flush = () => act(async () => {});
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("useDevOutbox", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiGetMock.mockReset();
    apiGetMock.mockResolvedValue([]);
  });
  afterEach(() => vi.useRealTimers());

  it("does not fetch before a customer is chosen", async () => {
    renderHook(() => useDevOutbox(null, true));
    await tick(POLL_MS * 3);

    expect(apiGetMock).not.toHaveBeenCalled();
  });

  it("fetches the chosen customer's texts straight away", async () => {
    apiGetMock.mockResolvedValue([text(1)]);
    const { result } = renderHook(() => useDevOutbox("cust-diya", false));
    await flush();

    expect(apiGetMock).toHaveBeenCalledExactlyOnceWith("/dev/outbox?customerId=cust-diya");
    expect(result.current.messages).toEqual([text(1)]);
  });

  it("encodes the customer id in the query string", async () => {
    renderHook(() => useDevOutbox("a b&c=d", false));
    await flush();

    expect(apiGetMock).toHaveBeenCalledWith("/dev/outbox?customerId=a%20b%26c%3Dd");
  });

  it("polls every 2 seconds while the call is live", async () => {
    renderHook(() => useDevOutbox("cust-diya", true));
    await flush();
    expect(apiGetMock).toHaveBeenCalledTimes(1);

    await tick(POLL_MS - 1);
    expect(apiGetMock).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(apiGetMock).toHaveBeenCalledTimes(2);
    await tick(POLL_MS);
    expect(apiGetMock).toHaveBeenCalledTimes(3);
  });

  it("shows a text that arrives on a later poll", async () => {
    const { result } = renderHook(() => useDevOutbox("cust-diya", true));
    await flush();
    expect(result.current.messages).toEqual([]);

    apiGetMock.mockResolvedValue([text(7, "Your code is 123456")]);
    await tick(POLL_MS);

    expect(result.current.messages.map((message) => message.body)).toEqual(["Your code is 123456"]);
  });

  it("does not poll when the call is not live", async () => {
    renderHook(() => useDevOutbox("cust-diya", false));
    await flush();

    await tick(POLL_MS * 5);

    expect(apiGetMock).toHaveBeenCalledTimes(1);
  });

  it("stops polling when the call ends", async () => {
    const { rerender } = renderHook(({ live }) => useDevOutbox("cust-diya", live), { initialProps: { live: true } });
    await flush();
    rerender({ live: false });
    await flush();
    const callsAtEnd = apiGetMock.mock.calls.length;

    await tick(POLL_MS * 5);

    expect(apiGetMock).toHaveBeenCalledTimes(callsAtEnd);
  });

  it("stops polling after unmount", async () => {
    const { unmount } = renderHook(() => useDevOutbox("cust-diya", true));
    await flush();
    unmount();
    apiGetMock.mockClear();

    await tick(POLL_MS * 5);

    expect(apiGetMock).not.toHaveBeenCalled();
  });

  it("fetches again at once when the customer changes", async () => {
    const { rerender } = renderHook(({ id }) => useDevOutbox(id, false), { initialProps: { id: "cust-diya" } });
    await flush();

    rerender({ id: "cust-aarav" });
    await flush();

    expect(apiGetMock).toHaveBeenLastCalledWith("/dev/outbox?customerId=cust-aarav");
  });

  it("never shows the previous customer's texts for the newly selected customer", async () => {
    apiGetMock.mockResolvedValueOnce([text(1, "Diya's code")]);
    const { result, rerender } = renderHook(({ id }) => useDevOutbox(id, false), { initialProps: { id: "cust-diya" } });
    await flush();
    expect(result.current.messages).toHaveLength(1);
    apiGetMock.mockReturnValueOnce(new Promise(() => {}));

    rerender({ id: "cust-aarav" });

    expect(result.current.messages).toEqual([]);
  });

  it("ignores a slow reply for a customer who is no longer selected", async () => {
    let resolveDiya: (messages: OutboxMessage[]) => void = () => {};
    apiGetMock.mockReturnValueOnce(new Promise((resolve) => (resolveDiya = resolve)));
    const { result, rerender } = renderHook(({ id }) => useDevOutbox(id, false), { initialProps: { id: "cust-diya" } });
    apiGetMock.mockResolvedValueOnce([text(2, "Aarav's code")]);

    rerender({ id: "cust-aarav" });
    await flush();
    await act(async () => resolveDiya([text(1, "Diya's code")]));

    expect(result.current.messages.map((message) => message.body)).toEqual(["Aarav's code"]);
  });

  it("clears the texts when the customer is deselected", async () => {
    apiGetMock.mockResolvedValue([text(1)]);
    const { result, rerender } = renderHook(({ id }: { id: string | null }) => useDevOutbox(id, false), {
      initialProps: { id: "cust-diya" as string | null },
    });
    await flush();

    rerender({ id: null });

    expect(result.current.messages).toEqual([]);
  });

  describe("when the outbox is switched off", () => {
    beforeEach(() => {
      apiGetMock.mockRejectedValue(new ApiError(404, "Not Found"));
    });

    it("reports the outbox as unavailable on a 404", async () => {
      const { result } = renderHook(() => useDevOutbox("cust-diya", true));
      expect(result.current.isAvailable).toBe(true);

      await flush();

      expect(result.current.isAvailable).toBe(false);
    });

    it("stops polling after a 404", async () => {
      renderHook(() => useDevOutbox("cust-diya", true));
      await flush();
      apiGetMock.mockClear();

      await tick(POLL_MS * 5);

      expect(apiGetMock).not.toHaveBeenCalled();
    });

    it("does not fetch again when another customer is chosen", async () => {
      const { rerender } = renderHook(({ id }) => useDevOutbox(id, true), { initialProps: { id: "cust-diya" } });
      await flush();
      apiGetMock.mockClear();

      rerender({ id: "cust-aarav" });
      await flush();

      expect(apiGetMock).not.toHaveBeenCalled();
    });
  });

  describe("when a fetch fails for another reason", () => {
    it.each([
      ["a server error", new ApiError(500, "boom")],
      ["a network failure", new TypeError("Failed to fetch")],
    ])("keeps the panel available after %s", async (_name, failure) => {
      apiGetMock.mockRejectedValueOnce(failure);
      const { result } = renderHook(() => useDevOutbox("cust-diya", true));
      await flush();

      expect(result.current.isAvailable).toBe(true);
    });

    it("recovers on the next poll", async () => {
      apiGetMock.mockRejectedValueOnce(new ApiError(500, "boom"));
      const { result } = renderHook(() => useDevOutbox("cust-diya", true));
      await flush();
      apiGetMock.mockResolvedValue([text(3)]);

      await tick(POLL_MS);

      expect(result.current.messages).toEqual([text(3)]);
    });

    it("keeps showing the texts it already has", async () => {
      apiGetMock.mockResolvedValueOnce([text(1)]);
      const { result } = renderHook(() => useDevOutbox("cust-diya", true));
      await flush();
      apiGetMock.mockRejectedValue(new ApiError(500, "boom"));

      await tick(POLL_MS);

      expect(result.current.messages).toEqual([text(1)]);
    });
  });
});
