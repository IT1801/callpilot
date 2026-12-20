import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { EscalationCard } from "@/lib/api-schemas";
import type { ServerEvent } from "@/lib/use-server-events";
import { anEscalationCard, anEscalationDetail } from "./escalation-fixtures";
import { EscalationInbox } from "./escalation-inbox";

const apiGet = vi.fn();
let deliverServerEvent: (event: ServerEvent) => void = () => {};
let isStreamConnected = true;

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));
vi.mock("@/lib/use-server-events", () => ({
  useServerEvents: (onEvent: (event: ServerEvent) => void) => {
    deliverServerEvent = onEvent;
    return { isConnected: isStreamConnected };
  },
}));

const LONGEST_WAIT = anEscalationCard({ id: "esc-a", customerName: "Aarav Mehta", waitSeconds: 300 });
const SHORTER_WAIT = anEscalationCard({
  id: "esc-b",
  customerName: "Diya Kapoor",
  maskedAccount: "XXXX 7364",
  tier: "T1",
  status: "callback_needed",
  waitSeconds: 45,
});

function serverHas(inbox: EscalationCard[]) {
  apiGet.mockImplementation((path: string) => {
    if (path === "/escalations") return Promise.resolve(inbox);
    const id = path.replace("/escalations/", "");
    return Promise.resolve(anEscalationDetail({ ...(inbox.find((card) => card.id === id) ?? {}), id }));
  });
}

function cardNames(): string[] {
  return screen
    .getAllByRole("listitem")
    .map((item) => within(item).getByText(/Aarav Mehta|Diya Kapoor|Rohan Deshmukh/).textContent ?? "");
}

describe("escalation inbox", () => {
  beforeEach(() => {
    apiGet.mockReset();
    isStreamConnected = true;
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows each escalation as a card in the order the server sent them", async () => {
    serverHas([LONGEST_WAIT, SHORTER_WAIT]);

    render(<EscalationInbox />);

    await screen.findByText("Diya Kapoor");
    expect(cardNames()).toEqual(["Aarav Mehta", "Diya Kapoor"]);
  });

  it("shows reason, tier, masked account, wait and Callback needed on the cards", async () => {
    serverHas([LONGEST_WAIT, SHORTER_WAIT]);

    render(<EscalationInbox />);

    const [first, second] = await screen.findAllByRole("button", { name: /Mehta|Kapoor/ });
    expect(first).toHaveTextContent("T0 Unverified");
    expect(first).toHaveTextContent("Waiting 05:00");
    expect(first).toHaveTextContent("The caller asked to speak to a person.");
    expect(second).toHaveTextContent("T1 Basic");
    expect(second).toHaveTextContent("XXXX 7364");
    expect(second).toHaveTextContent("Callback needed");
  });

  it("says nobody is waiting when the inbox is empty", async () => {
    serverHas([]);

    render(<EscalationInbox />);

    expect(await screen.findByRole("heading", { name: "No escalations waiting" })).toBeInTheDocument();
  });

  it("asks the supervisor to select an escalation before one is open", async () => {
    serverHas([LONGEST_WAIT]);

    render(<EscalationInbox />);

    expect(await screen.findByRole("heading", { name: "Select an escalation" })).toBeInTheDocument();
  });

  it("offers a retry when the inbox cannot be loaded", async () => {
    apiGet.mockRejectedValueOnce(new ApiError(500, "boom"));

    render(<EscalationInbox />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load escalations");
    serverHas([LONGEST_WAIT]);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Aarav Mehta")).toBeInTheDocument();
  });

  it("opens the handover summary of the selected card and marks the card current", async () => {
    serverHas([LONGEST_WAIT, SHORTER_WAIT]);
    render(<EscalationInbox />);

    await userEvent.click(await screen.findByRole("button", { name: /Diya Kapoor/ }));

    const packet = await screen.findByRole("region", { name: "Handover summary" });
    expect(within(packet).getByRole("heading", { name: "Diya Kapoor" })).toBeInTheDocument();
    expect(apiGet).toHaveBeenCalledWith("/escalations/esc-b");
    expect(screen.getByRole("button", { name: /Diya Kapoor/ })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("button", { name: /Aarav Mehta/ })).not.toHaveAttribute("aria-current");
  });

  it("warns that live updates are paused while the event stream is down", async () => {
    isStreamConnected = false;
    serverHas([LONGEST_WAIT]);

    render(<EscalationInbox />);

    expect(await screen.findByText("Live updates paused. Reconnecting…")).toBeInTheDocument();
  });

  it("does not warn while the event stream is connected", async () => {
    serverHas([LONGEST_WAIT]);

    render(<EscalationInbox />);

    await screen.findByText("Aarav Mehta");
    expect(screen.queryByText("Live updates paused. Reconnecting…")).not.toBeInTheDocument();
  });
});

describe("a new escalation arriving", () => {
  beforeEach(() => {
    apiGet.mockReset();
    isStreamConnected = true;
  });

  async function inboxThenArrival(arrival: ServerEvent) {
    serverHas([LONGEST_WAIT]);
    render(<EscalationInbox />);
    await screen.findByText("Aarav Mehta");
    serverHas([LONGEST_WAIT, SHORTER_WAIT]);
    act(() => deliverServerEvent(arrival));
  }

  const diyaArrives: ServerEvent = {
    type: "escalation.created",
    callId: "call-b",
    escalationId: "esc-b",
    customerName: "Diya Kapoor",
  };

  it("appears without a page refresh", async () => {
    await inboxThenArrival(diyaArrives);

    expect(await screen.findByText("Diya Kapoor")).toBeInTheDocument();
  });

  it("is announced politely to screen readers with the customer's name", async () => {
    await inboxThenArrival(diyaArrives);

    const live = screen.getByText("New escalation from Diya Kapoor").closest("p")!;
    expect(live.textContent).not.toMatch(/urgent/i);
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveAttribute("role", "status");
    expect(live).toHaveClass("sr-only");
  });

  it("is announced again when the same customer escalates a second time", async () => {
    await inboxThenArrival(diyaArrives);
    const firstAnnouncement = screen.getByText("New escalation from Diya Kapoor");
    const region = firstAnnouncement.closest("p");

    act(() => deliverServerEvent({ ...diyaArrives, escalationId: "esc-c", callId: "call-c" }));

    const secondAnnouncement = screen.getByText("New escalation from Diya Kapoor");
    expect(secondAnnouncement.closest("p")).toBe(region);
    expect(secondAnnouncement).not.toBe(firstAnnouncement);
    expect(firstAnnouncement).not.toBeInTheDocument();
  });

  it("keeps the same announcement element when the same escalation event repeats", async () => {
    await inboxThenArrival(diyaArrives);
    const first = screen.getByText("New escalation from Diya Kapoor");

    act(() => deliverServerEvent(diyaArrives));

    expect(screen.getByText("New escalation from Diya Kapoor")).toBe(first);
  });

  it("shows no urgency wording or siren icon anywhere in the inbox", async () => {
    serverHas([LONGEST_WAIT, SHORTER_WAIT]);

    const { container } = render(<EscalationInbox />);
    await screen.findByText("Diya Kapoor");

    expect(screen.queryByText(/urgent/i)).not.toBeInTheDocument();
    expect(container.querySelector(".lucide-siren")).toBeNull();
  });

  it("is flagged New until the supervisor selects it", async () => {
    await inboxThenArrival(diyaArrives);
    const card = await screen.findByRole("button", { name: /Diya Kapoor/ });
    expect(within(card).getByText("New")).toBeInTheDocument();

    await userEvent.click(card);

    expect(within(screen.getByRole("button", { name: /Diya Kapoor/ })).queryByText("New")).not.toBeInTheDocument();
  });

  it("reloads the inbox from the server", async () => {
    await inboxThenArrival(diyaArrives);

    await waitFor(() => expect(apiGet.mock.calls.filter(([path]) => path === "/escalations")).toHaveLength(2));
  });

  it("is not announced when the event is only an update to an existing escalation", async () => {
    await inboxThenArrival({ type: "escalation.updated", callId: "call-a", escalationId: "esc-a" });

    expect(screen.queryByText(/New escalation/)).not.toBeInTheDocument();
    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("is ignored when the event is about calls rather than escalations", async () => {
    await inboxThenArrival({ type: "call.updated", callId: "call-a" });

    expect(screen.queryByText(/New escalation/)).not.toBeInTheDocument();
    expect(apiGet.mock.calls.filter(([path]) => path === "/escalations")).toHaveLength(1);
  });

  it("refreshes the open handover summary when its escalation is updated", async () => {
    serverHas([LONGEST_WAIT]);
    render(<EscalationInbox />);
    await userEvent.click(await screen.findByRole("button", { name: /Aarav Mehta/ }));
    await screen.findByRole("region", { name: "Handover summary" });
    const detailLoads = () => apiGet.mock.calls.filter(([path]) => path === "/escalations/esc-a").length;
    expect(detailLoads()).toBe(1);

    act(() => deliverServerEvent({ type: "escalation.updated", callId: "call-a", escalationId: "esc-a" }));

    await waitFor(() => expect(detailLoads()).toBe(2));
  });
});

describe("the wait clock in the inbox", () => {
  beforeEach(() => {
    apiGet.mockReset();
    isStreamConnected = true;
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-03-02T10:00:00Z"));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  async function renderInboxWith(waitSeconds: number) {
    serverHas([anEscalationCard({ waitSeconds, waitingSince: "2001-01-01T00:00:00Z" })]);
    render(<EscalationInbox />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  it("starts from the wait the server reported, whatever the browser thinks the date is", async () => {
    await renderInboxWith(134);

    expect(screen.getByText("Waiting 02:14")).toBeInTheDocument();
  });

  it("ticks up one second at a time while the supervisor watches", async () => {
    await renderInboxWith(134);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });

    expect(screen.getByText("Waiting 02:17")).toBeInTheDocument();
  });

  it("does not tick a callback's wait while the supervisor watches", async () => {
    serverHas([anEscalationCard({ status: "callback_needed", waitSeconds: 134 })]);
    render(<EscalationInbox />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });

    expect(screen.getByText("Waited 02:14")).toBeInTheDocument();
  });

  it("starts the count again from the server's figure when the inbox is reloaded", async () => {
    await renderInboxWith(134);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    serverHas([anEscalationCard({ waitSeconds: 200 })]);

    await act(async () => {
      deliverServerEvent({ type: "escalation.updated", callId: "call-1", escalationId: "esc-1" });
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(screen.getByText("Waiting 03:20")).toBeInTheDocument();
  });
});
