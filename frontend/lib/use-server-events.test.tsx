import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useServerEvents, type ServerEvent } from "./use-server-events";

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  private listeners = new Map<string, (message: MessageEvent<string>) => void>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (message: MessageEvent<string>) => void) {
    this.listeners.set(type, listener);
  }

  close() {
    this.closed = true;
  }

  emit(type: string, payload: object) {
    this.listeners.get(type)?.({ data: JSON.stringify(payload) } as MessageEvent<string>);
  }

  hasListenerFor(type: string) {
    return this.listeners.has(type);
  }
}

function Listener({ onEvent }: { onEvent: (event: ServerEvent) => void }) {
  const { isConnected } = useServerEvents(onEvent);
  return <p>{isConnected ? "connected" : "disconnected"}</p>;
}

describe("server event stream", () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.stubGlobal("EventSource", FakeEventSource);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const stream = () => FakeEventSource.instances[0];

  it("opens one stream on the events endpoint", () => {
    render(<Listener onEvent={() => {}} />);

    expect(FakeEventSource.instances.map((source) => source.url)).toEqual(["/api/events"]);
  });

  it("passes escalation.created events, with the customer name, to the handler", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() =>
      stream().emit("escalation.created", {
        type: "escalation.created",
        escalationId: "e1",
        callId: "c1",
        customerName: "Aarav Mehta",
      }),
    );

    expect(onEvent).toHaveBeenCalledWith({
      type: "escalation.created",
      escalationId: "e1",
      callId: "c1",
      customerName: "Aarav Mehta",
    });
  });

  it("passes isUrgent through on escalation.created events", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() =>
      stream().emit("escalation.created", { type: "escalation.created", escalationId: "e1", callId: "c1", customerName: "Karan Joshi", isUrgent: true }),
    );

    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ isUrgent: true }));
  });

  it("leaves isUrgent undefined when the event does not carry it", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() => stream().emit("escalation.created", { type: "escalation.created", escalationId: "e1", callId: "c1", customerName: "Karan Joshi" }));

    expect(onEvent.mock.calls[0][0].isUrgent).toBeUndefined();
  });

  it("passes escalation.updated events to the handler", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() => stream().emit("escalation.updated", { type: "escalation.updated", escalationId: "e1", callId: "c1" }));

    expect(onEvent).toHaveBeenCalledWith(expect.objectContaining({ type: "escalation.updated", escalationId: "e1" }));
  });

  it("passes campaign.updated events, with the campaign id, to the handler", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() => stream().emit("campaign.updated", { type: "campaign.updated", campaignId: "camp-1" }));

    expect(onEvent).toHaveBeenCalledWith({ type: "campaign.updated", campaignId: "camp-1" });
  });

  it("leaves callId undefined on an event that carries none", () => {
    const onEvent = vi.fn();
    render(<Listener onEvent={onEvent} />);

    act(() => stream().emit("campaign.updated", { type: "campaign.updated", campaignId: "camp-1" }));

    expect(onEvent.mock.calls[0][0].callId).toBeUndefined();
  });

  it.each(["call.updated", "turn.added", "turn.timed", "escalation.created", "escalation.updated", "campaign.updated"])(
    "listens for %s events",
    (type) => {
      render(<Listener onEvent={() => {}} />);

      expect(stream().hasListenerFor(type)).toBe(true);
    },
  );

  it("always calls the latest handler, not the one from the first render", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = render(<Listener onEvent={first} />);
    rerender(<Listener onEvent={second} />);

    act(() => stream().emit("call.updated", { type: "call.updated", callId: "c1" }));

    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it("reports disconnected until the stream opens, then connected", () => {
    render(<Listener onEvent={() => {}} />);
    expect(screen.getByText("disconnected")).toBeInTheDocument();

    act(() => stream().onopen?.());

    expect(screen.getByText("connected")).toBeInTheDocument();
  });

  it("reports disconnected again when the stream errors", () => {
    render(<Listener onEvent={() => {}} />);
    act(() => stream().onopen?.());

    act(() => stream().onerror?.());

    expect(screen.getByText("disconnected")).toBeInTheDocument();
  });

  it("closes the stream when the page goes away", () => {
    const { unmount } = render(<Listener onEvent={() => {}} />);

    unmount();

    expect(stream().closed).toBe(true);
  });
});
