import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource, installFakeEventSource, openStreams } from "@/test/fake-event-source";
import { useRingEvents } from "./use-ring-events";

const RING = { ticket: "ticket-1", caller: "Nova Bank" };
const stream = () => FakeEventSource.instances.at(-1) as FakeEventSource;

describe("useRingEvents", () => {
  beforeEach(installFakeEventSource);
  afterEach(() => vi.unstubAllGlobals());

  it("opens no stream until a customer is chosen", () => {
    const { result } = renderHook(() => useRingEvents(null));

    expect(FakeEventSource.instances).toHaveLength(0);
    expect(result.current.ring).toBeNull();
    expect(result.current.isListening).toBe(false);
  });

  it("listens for rings for the chosen customer", () => {
    renderHook(() => useRingEvents("cust-aarav"));

    expect(stream().url).toBe("/api/softphone/events?customerId=cust-aarav");
  });

  it("encodes the customer id in the stream address", () => {
    renderHook(() => useRingEvents("a&b=c"));

    expect(stream().url).toBe("/api/softphone/events?customerId=a%26b%3Dc");
  });

  it("is not listening until the stream opens", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));

    expect(result.current.isListening).toBe(false);

    stream().open();

    expect(result.current.isListening).toBe(true);
  });

  it("stops listening when the stream errors", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().open();

    stream().fail();

    expect(result.current.isListening).toBe(false);
  });

  it("starts listening again when the stream reopens after an error", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().open();
    stream().fail();

    stream().open();

    expect(result.current.isListening).toBe(true);
  });

  it("has no ring until the server says the phone is ringing", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().open();

    expect(result.current.ring).toBeNull();
  });

  it("holds the ticket and caller when the phone rings", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));

    stream().emit("ringing", RING);

    expect(result.current.ring).toMatchObject(RING);
  });

  it("drops the ring when the server says it ended", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().emit("ringing", RING);

    stream().emit("ring_ended");

    expect(result.current.ring).toBeNull();
  });

  it("drops the ring when it is cleared, such as after answering", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().emit("ringing", RING);

    act(() => result.current.clearRing());

    expect(result.current.ring).toBeNull();
  });

  it("shows the newest ring when the phone rings again", () => {
    const { result } = renderHook(() => useRingEvents("cust-aarav"));
    stream().emit("ringing", RING);

    stream().emit("ringing", { ticket: "ticket-2", caller: "Nova Bank" });

    expect(result.current.ring?.ticket).toBe("ticket-2");
  });

  it("closes the old stream and opens one for the new customer when the phone owner changes", () => {
    const { rerender } = renderHook(({ id }) => useRingEvents(id), { initialProps: { id: "cust-aarav" } });

    rerender({ id: "cust-diya" });

    expect(openStreams().map((source) => source.url)).toEqual(["/api/softphone/events?customerId=cust-diya"]);
  });

  it("never shows the previous customer's ring to the new customer", () => {
    const { result, rerender } = renderHook(({ id }) => useRingEvents(id), { initialProps: { id: "cust-aarav" } });
    stream().emit("ringing", RING);

    rerender({ id: "cust-diya" });

    expect(result.current.ring).toBeNull();
    expect(result.current.isListening).toBe(false);
  });

  it("closes the stream and shows no ring when the customer is unchosen", () => {
    const { result, rerender } = renderHook(({ id }) => useRingEvents(id), {
      initialProps: { id: "cust-aarav" as string | null },
    });
    stream().emit("ringing", RING);

    rerender({ id: null });

    expect(openStreams()).toHaveLength(0);
    expect(result.current.ring).toBeNull();
  });

  it("closes the stream when the page goes away", () => {
    const { unmount } = renderHook(() => useRingEvents("cust-aarav"));

    unmount();

    expect(openStreams()).toHaveLength(0);
  });
});
