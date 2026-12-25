import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connectCall, type CallDependencies, type CallHandle } from "@/features/call/call-client";
import { ApiError, apiGet, apiPost } from "@/lib/api";
import type { DemoConfig, OutboxMessage } from "@/lib/api-schemas";
import { FakeEventSource, installFakeEventSource, openStreams } from "@/test/fake-event-source";
import { SoftphoneScreen } from "./softphone-screen";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: vi.fn(),
  apiPost: vi.fn(),
}));
vi.mock("@/features/call/call-client", () => ({ connectCall: vi.fn() }));
vi.mock("@/features/theme/theme-toggle", () => ({ ThemeToggle: () => null }));

const customers = [
  { id: "cust-aarav", name: "Aarav Mehta", maskedPhone: "+91 ••••• 43210" },
  { id: "cust-diya", name: "Diya Kapoor", maskedPhone: "+91 ••••• 55678" },
];
const outboxText: OutboxMessage = { id: 1, toMaskedPhone: "+91 ••••• 43210", body: "Code 482915", sentAt: "2026-12-24T06:30:00Z" };

let deps: CallDependencies;

function arrangeBackend(config: DemoConfig = { fakeProviders: true, devOutbox: true }) {
  vi.mocked(apiGet).mockImplementation(async (path: string) => {
    if (path === "/demo/customers") return customers;
    if (path === "/demo/config") return config;
    if (path.startsWith("/dev/outbox")) return [outboxText];
    throw new Error(`unexpected GET ${path}`);
  });
}

const stream = () => FakeEventSource.instances.at(-1) as FakeEventSource;
const outboxRequests = () => vi.mocked(apiGet).mock.calls.filter(([path]) => String(path).startsWith("/dev/outbox"));

async function chooseOwner(name: RegExp) {
  await userEvent.click(await screen.findByRole("combobox", { name: "This is the phone of" }));
  await userEvent.click(await screen.findByRole("option", { name }));
}

async function answerRingFor(name: RegExp) {
  await chooseOwner(name);
  stream().emit("ringing", { ticket: "ticket-1", caller: "Nova Bank" });
  await userEvent.click(await screen.findByRole("button", { name: "Answer" }));
  await screen.findByRole("button", { name: "Hang up" });
}

describe("SoftphoneScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    installFakeEventSource();
    arrangeBackend();
    vi.mocked(apiPost).mockResolvedValue(undefined);
    vi.mocked(connectCall).mockImplementation(async (given) => {
      deps = given;
      return { hangUp: vi.fn(), sendFakeUtterance: vi.fn(), sendDtmf: vi.fn() } as unknown as CallHandle;
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  describe("choosing whose phone it is", () => {
    it("offers the seeded customers", async () => {
      render(<SoftphoneScreen />);

      await userEvent.click(await screen.findByRole("combobox", { name: "This is the phone of" }));

      expect(await screen.findByRole("option", { name: /Aarav Mehta/ })).toBeInTheDocument();
      expect(screen.getByRole("option", { name: /Diya Kapoor/ })).toBeInTheDocument();
    });

    it("listens for no rings, and shows no waiting message, until someone is chosen", async () => {
      render(<SoftphoneScreen />);
      await screen.findByRole("combobox", { name: "This is the phone of" });

      expect(screen.queryByText("Waiting for calls")).not.toBeInTheDocument();
      expect(FakeEventSource.instances).toHaveLength(0);
    });

    it("shows 'Waiting for calls' once a customer is chosen", async () => {
      render(<SoftphoneScreen />);

      await chooseOwner(/Aarav Mehta/);

      expect(screen.getByText("Waiting for calls")).toBeInTheDocument();
    });

    it("says it is connecting to the phone line until the ring stream opens", async () => {
      render(<SoftphoneScreen />);
      await chooseOwner(/Aarav Mehta/);
      expect(screen.getByText("Connecting to the phone line…")).toBeInTheDocument();

      stream().open();

      expect(screen.queryByText("Connecting to the phone line…")).not.toBeInTheDocument();
    });

    it("listens for rings for the chosen customer only, switching when another is chosen", async () => {
      render(<SoftphoneScreen />);
      await chooseOwner(/Aarav Mehta/);

      await chooseOwner(/Diya Kapoor/);

      expect(openStreams().map((source) => source.url)).toEqual(["/api/softphone/events?customerId=cust-diya"]);
    });
  });

  describe("loading", () => {
    it("shows a loading placeholder before the customers arrive", () => {
      vi.mocked(apiGet).mockReturnValue(new Promise(() => {}));

      const { container } = render(<SoftphoneScreen />);

      expect(container.querySelector('[data-slot="skeleton"]')).toBeInTheDocument();
    });

    it("shows an error with Retry when the customers can't be loaded, and recovers on Retry", async () => {
      vi.mocked(apiGet).mockRejectedValueOnce(new ApiError(500, "Server Error"));
      render(<SoftphoneScreen />);
      expect(await screen.findByText("Couldn't load the softphone.")).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: "Retry" }));

      expect(await screen.findByRole("combobox", { name: "This is the phone of" })).toBeInTheDocument();
    });
  });

  describe("an incoming call", () => {
    it("rings, from Nova Bank, with Answer and Decline, when a run dials the chosen borrower", async () => {
      render(<SoftphoneScreen />);
      await chooseOwner(/Aarav Mehta/);

      stream().emit("ringing", { ticket: "ticket-1", caller: "Nova Bank" });

      expect(await screen.findByRole("heading", { name: "Nova Bank" })).toBeInTheDocument();
      expect(screen.getByText("Incoming call")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Answer" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Decline" })).toBeInTheDocument();
      expect(screen.queryByText("Waiting for calls")).not.toBeInTheDocument();
    });

    it("goes back to waiting after Decline", async () => {
      render(<SoftphoneScreen />);
      await chooseOwner(/Aarav Mehta/);
      stream().emit("ringing", { ticket: "ticket-1", caller: "Nova Bank" });

      await userEvent.click(await screen.findByRole("button", { name: "Decline" }));

      expect(await screen.findByText("Waiting for calls")).toBeInTheDocument();
      expect(apiPost).toHaveBeenCalledWith("/softphone/decline", { ticket: "ticket-1" });
    });

    it("shows the decline failure on the ringing screen", async () => {
      vi.mocked(apiPost).mockRejectedValue(new ApiError(500, "Server Error"));
      render(<SoftphoneScreen />);
      await chooseOwner(/Aarav Mehta/);
      stream().emit("ringing", { ticket: "ticket-1", caller: "Nova Bank" });

      await userEvent.click(await screen.findByRole("button", { name: "Decline" }));

      expect(await screen.findByText("Couldn't decline the call. Try again.")).toBeInTheDocument();
    });
  });

  describe("on a call", () => {
    it("opens the call on Answer and shows the call controls instead of the ring", async () => {
      render(<SoftphoneScreen />);

      await answerRingFor(/Aarav Mehta/);

      expect(deps.socketUrl).toMatch(/\/ws\/softphone\?ticket=ticket-1$/);
      expect(screen.queryByText("Incoming call")).not.toBeInTheDocument();
    });

    it("locks the phone owner during the call, and says why", async () => {
      render(<SoftphoneScreen />);

      await answerRingFor(/Aarav Mehta/);

      expect(screen.getByRole("combobox", { name: "This is the phone of" })).toBeDisabled();
      expect(screen.getByText("Can't change whose phone this is during a call.")).toBeInTheDocument();
    });

    it("shows the customer's texts when the dev outbox is on", async () => {
      render(<SoftphoneScreen />);

      await answerRingFor(/Aarav Mehta/);

      expect(await screen.findByRole("region", { name: "Text messages" })).toHaveTextContent("Code 482915");
    });

    it("never asks for texts, or shows them, when the dev outbox is off", async () => {
      arrangeBackend({ fakeProviders: true, devOutbox: false });
      render(<SoftphoneScreen />);

      await answerRingFor(/Aarav Mehta/);

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
      expect(outboxRequests()).toHaveLength(0);
    });

    it("hides the outbox when the server says it is not available", async () => {
      vi.mocked(apiGet).mockImplementation(async (path: string) => {
        if (path === "/demo/customers") return customers;
        if (path === "/demo/config") return { fakeProviders: true, devOutbox: true };
        throw new ApiError(404, "Not Found");
      });
      render(<SoftphoneScreen />);

      await answerRingFor(/Aarav Mehta/);

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
    });

    it("unlocks the phone owner, and waits for calls, after Done", async () => {
      render(<SoftphoneScreen />);
      await answerRingFor(/Aarav Mehta/);
      act(() => deps.onClosed());

      await userEvent.click(await screen.findByRole("button", { name: "Done" }));

      expect(await screen.findByText("Waiting for calls")).toBeInTheDocument();
      expect(screen.getByRole("combobox", { name: "This is the phone of" })).toBeEnabled();
    });
  });
});
