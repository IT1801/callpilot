import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EscalationCard } from "@/lib/api-schemas";
import type { ServerEvent } from "@/lib/use-server-events";
import { anEscalationCard, anEscalationDetail } from "./escalation-fixtures";
import { EscalationInbox } from "./escalation-inbox";

const apiGet = vi.fn();
let deliverServerEvent: (event: ServerEvent) => void = () => {};

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));
vi.mock("@/lib/use-server-events", () => ({
  useServerEvents: (onEvent: (event: ServerEvent) => void) => {
    deliverServerEvent = onEvent;
    return { isConnected: true };
  },
}));

const URGENT_SHORT_WAIT = anEscalationCard({ id: "esc-u", customerName: "Karan Joshi", isUrgent: true, waitSeconds: 20 });
const PLAIN_LONG_WAIT = anEscalationCard({ id: "esc-p", customerName: "Aarav Mehta", waitSeconds: 600 });

function serverHas(inbox: EscalationCard[]) {
  apiGet.mockImplementation((path: string) => {
    if (path === "/escalations") return Promise.resolve(inbox);
    const id = path.replace("/escalations/", "");
    return Promise.resolve(anEscalationDetail({ ...(inbox.find((card) => card.id === id) ?? {}), id }));
  });
}

const cardFor = (name: RegExp) => screen.getByRole("button", { name });

describe("urgent escalations in the inbox", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders the server's order, so an urgent card with a short wait stays above a longer non-urgent wait", async () => {
    serverHas([URGENT_SHORT_WAIT, PLAIN_LONG_WAIT]);

    render(<EscalationInbox />);

    await screen.findByText("Aarav Mehta");
    const names = screen.getAllByRole("listitem").map((item) => within(item).getByText(/Karan Joshi|Aarav Mehta/).textContent);
    expect(names).toEqual(["Karan Joshi", "Aarav Mehta"]);
  });

  it("marks only the urgent card as urgent", async () => {
    serverHas([URGENT_SHORT_WAIT, PLAIN_LONG_WAIT]);

    render(<EscalationInbox />);

    await screen.findByText("Aarav Mehta");
    expect(cardFor(/Karan Joshi/)).toHaveTextContent("Urgent");
    expect(cardFor(/Aarav Mehta/)).not.toHaveTextContent(/urgent/i);
  });
});

describe("a new escalation arriving", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  const arrival = (overrides: Partial<ServerEvent> = {}): ServerEvent => ({
    type: "escalation.created",
    callId: "call-u",
    escalationId: "esc-u",
    customerName: "Karan Joshi",
    ...overrides,
  });

  async function inboxThenArrival(event: ServerEvent, afterArrival: EscalationCard[] = [URGENT_SHORT_WAIT, PLAIN_LONG_WAIT]) {
    serverHas([PLAIN_LONG_WAIT]);
    render(<EscalationInbox />);
    await screen.findByText("Aarav Mehta");
    serverHas(afterArrival);
    act(() => deliverServerEvent(event));
    await screen.findByText("Karan Joshi");
  }

  it("announces an urgent arrival as 'New urgent escalation from {customer}'", async () => {
    await inboxThenArrival(arrival({ isUrgent: true }));

    const live = screen.getByText("New urgent escalation from Karan Joshi").closest("p")!;
    expect(live).toHaveAttribute("aria-live", "polite");
    expect(live).toHaveClass("sr-only");
  });

  it("announces a non-urgent arrival without the word urgent", async () => {
    await inboxThenArrival(arrival({ isUrgent: false }), [anEscalationCard({ id: "esc-u", customerName: "Karan Joshi" }), PLAIN_LONG_WAIT]);

    expect(screen.getByText("New escalation from Karan Joshi")).toBeInTheDocument();
    expect(screen.queryByText(/New urgent escalation/)).not.toBeInTheDocument();
  });

  it("treats an event without isUrgent as non-urgent", async () => {
    await inboxThenArrival(arrival(), [anEscalationCard({ id: "esc-u", customerName: "Karan Joshi" }), PLAIN_LONG_WAIT]);

    expect(screen.getByText("New escalation from Karan Joshi")).toBeInTheDocument();
    expect(screen.queryByText(/urgent/i)).not.toBeInTheDocument();
  });

  it("flashes the new urgent card, and the cue is carried by CSS rather than a script timer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await inboxThenArrival(arrival({ isUrgent: true }));
    expect(cardFor(/Karan Joshi/)).toHaveClass("animate-urgent-flash");

    await act(() => vi.advanceTimersByTimeAsync(2_500));

    // The 2s animation ends in CSS; the card is still marked New until it is selected.
    expect(within(cardFor(/Karan Joshi/)).getByText("New")).toBeInTheDocument();
  });

  it("does not flash cards already in the inbox", async () => {
    await inboxThenArrival(arrival({ isUrgent: true }), [{ ...URGENT_SHORT_WAIT, id: "esc-new" }, { ...PLAIN_LONG_WAIT, isUrgent: true }]);

    expect(cardFor(/Aarav Mehta/)).not.toHaveClass("animate-urgent-flash");
  });

  it("does not flash a non-urgent arrival", async () => {
    await inboxThenArrival(arrival({ isUrgent: false }), [anEscalationCard({ id: "esc-u", customerName: "Karan Joshi" }), PLAIN_LONG_WAIT]);

    expect(cardFor(/Karan Joshi/)).not.toHaveClass("animate-urgent-flash");
  });

  it("stops flashing once the supervisor selects the card", async () => {
    await inboxThenArrival(arrival({ isUrgent: true }));

    await userEvent.click(cardFor(/Karan Joshi/));

    expect(cardFor(/Karan Joshi/)).not.toHaveClass("animate-urgent-flash");
  });
});
