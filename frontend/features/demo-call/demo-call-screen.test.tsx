import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiGet, apiPost } from "@/lib/api";
import type { OutboxMessage } from "@/lib/api-schemas";
import { connectDemoCall, type DemoCallDependencies, type DemoCallHandle } from "./demo-call-client";
import { DemoCallScreen } from "./demo-call-screen";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: vi.fn(),
  apiPost: vi.fn(),
}));
vi.mock("./demo-call-client", () => ({ connectDemoCall: vi.fn() }));

const customers = [
  { id: "cust-aarav", name: "Aarav Mehta", maskedPhone: "+91 ••••• 43210" },
  { id: "cust-diya", name: "Diya Kapoor", maskedPhone: "+91 ••••• 55678" },
];
const diyaText: OutboxMessage = { id: 1, toMaskedPhone: "+91 ••••• 55678", body: "Code 482915", sentAt: "2026-12-22T09:45:30Z" };
const aaravText: OutboxMessage = { id: 2, toMaskedPhone: "+91 ••••• 43210", body: "Code 111222", sentAt: "2026-12-22T09:45:30Z" };

let deps: DemoCallDependencies;
let handle: { [K in keyof DemoCallHandle]: ReturnType<typeof vi.fn> };
let outboxByCustomer: Record<string, OutboxMessage[]>;
let outboxStatus: number | null;

function arrangeBackend({ devOutbox = true, config = { fakeProviders: true, devOutbox } as unknown } = {}) {
  outboxStatus = devOutbox ? null : 404;
  outboxByCustomer = { "cust-diya": [diyaText], "cust-aarav": [aaravText] };
  vi.mocked(apiGet).mockImplementation(async (path: string) => {
    if (path === "/demo/customers") return customers;
    if (path === "/demo/config") return config;
    if (path.startsWith("/dev/outbox")) {
      if (outboxStatus) throw new ApiError(outboxStatus, "Not Found");
      return outboxByCustomer[new URL(path, "http://x").searchParams.get("customerId") ?? ""];
    }
    throw new Error(`unexpected GET ${path}`);
  });
  vi.mocked(apiPost).mockResolvedValue({ ticket: "t" });
  handle = { hangUp: vi.fn(), sendFakeUtterance: vi.fn(), sendDtmf: vi.fn() };
  vi.mocked(connectDemoCall).mockImplementation(async (given) => {
    deps = given;
    return handle as unknown as DemoCallHandle;
  });
}

async function chooseCustomer(name: RegExp) {
  await userEvent.click(await screen.findByRole("combobox", { name: "Calling as" }));
  await userEvent.click(await screen.findByRole("option", { name }));
}

async function startCallAs(name: RegExp) {
  await chooseCustomer(name);
  await userEvent.click(screen.getByRole("button", { name: "Start call" }));
  await screen.findByRole("button", { name: "Hang up" });
}

const serverSays = (state: { tier: "T0" | "T1" | "T2"; awaitingPasscode: boolean }) => act(() => deps.onCallState(state));
const typeCode = (code: string) => code.split("").forEach((key) => fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key }));
const keypad = () => screen.queryByRole("group", { name: "Passcode keypad" });

describe("Demo call screen: passcode step", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    arrangeBackend();
  });

  describe("tier badge", () => {
    it("shows no tier before the server reports one", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      expect(screen.queryByText(/^T[012] /)).not.toBeInTheDocument();
    });

    it.each([
      ["T0", "T0 Unverified"],
      ["T1", "T1 Basic"],
      ["T2", "T2 Verified"],
    ] as const)("shows %s as '%s'", async (tier, label) => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      await serverSays({ tier, awaitingPasscode: false });

      expect(screen.getByText(label)).toBeVisible();
    });

    it("moves from T1 Basic to T2 Verified when the server reports the change", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });

      await serverSays({ tier: "T2", awaitingPasscode: false });

      expect(screen.queryByText("T1 Basic")).not.toBeInTheDocument();
      expect(screen.getByText("T2 Verified")).toBeVisible();
    });
  });

  describe("keypad visibility", () => {
    it("is hidden at the start of the call", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      expect(keypad()).not.toBeInTheDocument();
    });

    it("is hidden when the call state says the agent is not waiting for the code", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      await serverSays({ tier: "T0", awaitingPasscode: false });

      expect(keypad()).not.toBeInTheDocument();
    });

    it("appears when the agent is waiting for the code", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(keypad()).toBeVisible();
    });

    it("disappears when the code is no longer awaited", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });

      await serverSays({ tier: "T2", awaitingPasscode: false });

      expect(keypad()).not.toBeInTheDocument();
    });

    it("disappears when the call ends while the code is still awaited", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });

      act(() => deps.onClosed());

      expect(keypad()).not.toBeInTheDocument();
      expect(screen.getByText("T1 Basic")).toBeVisible();
    });

    it("sends the typed code to the call", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });

      typeCode("482915");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });

      expect(handle.sendDtmf).toHaveBeenCalledExactlyOnceWith("482915");
    });
  });

  describe("DTMF sent status", () => {
    async function submitCode() {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });
      typeCode("482915");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });
    }

    it("is not shown before a code is sent", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(screen.queryByText("DTMF sent")).not.toBeInTheDocument();
    });

    it("appears after the code is sent", async () => {
      await submitCode();

      expect(screen.getByText("DTMF sent")).toBeVisible();
    });

    it("stays after the keypad has gone away", async () => {
      await submitCode();

      await serverSays({ tier: "T2", awaitingPasscode: false });

      expect(keypad()).not.toBeInTheDocument();
      expect(screen.getByText("DTMF sent")).toBeVisible();
    });

    it("stays after the call has ended", async () => {
      await submitCode();

      act(() => deps.onClosed());

      expect(screen.getByText("DTMF sent")).toBeVisible();
    });

    it("is cleared when a new call starts", async () => {
      await submitCode();
      act(() => deps.onClosed());

      await userEvent.click(screen.getByRole("button", { name: "Start call" }));
      await screen.findByRole("button", { name: "Hang up" });

      expect(screen.queryByText("DTMF sent")).not.toBeInTheDocument();
    });

    it("also clears the old tier when a new call starts", async () => {
      await submitCode();
      act(() => deps.onClosed());

      await userEvent.click(screen.getByRole("button", { name: "Start call" }));
      await screen.findByRole("button", { name: "Hang up" });

      expect(screen.queryByText(/^T[012] /)).not.toBeInTheDocument();
    });
  });

  describe("keypad after a resend offer", () => {
    async function codeSentAndExpired() {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);
      await serverSays({ tier: "T1", awaitingPasscode: true });
      typeCode("123");
    }

    it("hides while the agent's send-a-new-code offer is open", async () => {
      await codeSentAndExpired();

      await serverSays({ tier: "T1", awaitingPasscode: false });

      expect(keypad()).not.toBeInTheDocument();
    });

    it("comes back empty after the resend, without the half-typed digits", async () => {
      await codeSentAndExpired();
      expect(screen.getByText("3 of 6 digits entered")).toBeVisible();
      await serverSays({ tier: "T1", awaitingPasscode: false });

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(keypad()).toBeVisible();
      expect(screen.getByText("0 of 6 digits entered")).toBeVisible();
    });

    it("sends the new code from the re-shown keypad", async () => {
      await codeSentAndExpired();
      await serverSays({ tier: "T1", awaitingPasscode: false });
      await serverSays({ tier: "T1", awaitingPasscode: true });

      typeCode("654321");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });

      expect(handle.sendDtmf).toHaveBeenCalledExactlyOnceWith("654321");
    });

    it("shows a single DTMF sent line after the first code and again after the second", async () => {
      await codeSentAndExpired();
      typeCode("456");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });
      await serverSays({ tier: "T1", awaitingPasscode: false });
      await serverSays({ tier: "T1", awaitingPasscode: true });
      typeCode("654321");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });

      expect(screen.getAllByText("DTMF sent")).toHaveLength(1);
    });

    it("clears the earlier DTMF sent line when the keypad comes back for a new code", async () => {
      await codeSentAndExpired();
      typeCode("456");
      fireEvent.keyDown(screen.getByRole("group", { name: "Passcode keypad" }), { key: "Enter" });
      expect(screen.getByText("DTMF sent")).toBeVisible();
      await serverSays({ tier: "T1", awaitingPasscode: false });
      expect(screen.getByText("DTMF sent")).toBeVisible();

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(screen.queryByText("DTMF sent")).not.toBeInTheDocument();
    });
  });

  describe("transcript action card", () => {
    it("renders the Card blocked card on the line that carries the action", async () => {
      render(<DemoCallScreen />);
      await startCallAs(/Diya/);

      act(() =>
        deps.onTranscript({
          speaker: "ai",
          text: "Done. Reference REF-YRSMHQ2A.",
          offsetMs: 1000,
          action: { kind: "card_blocked", reference: "REF-YRSMHQ2A", cards: [{ type: "debit", lastFour: "6183" }] },
        }),
      );

      const card = screen.getByTestId("card-blocked-action");
      expect(within(card).getByText("Debit card ending 6183")).toBeVisible();
      expect(within(card).getByText("REF-YRSMHQ2A")).toBeVisible();
    });
  });

  describe("text message outbox panel", () => {
    it("is hidden until a customer is chosen", async () => {
      render(<DemoCallScreen />);
      await screen.findByRole("combobox", { name: "Calling as" });

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
    });

    it("shows the texts sent to the chosen customer, before any call starts", async () => {
      render(<DemoCallScreen />);

      await chooseCustomer(/Diya/);

      expect(await screen.findByText("Code 482915")).toBeVisible();
    });

    it("shows only the selected customer's texts", async () => {
      render(<DemoCallScreen />);
      await chooseCustomer(/Diya/);
      await screen.findByText("Code 482915");

      expect(screen.queryByText("Code 111222")).not.toBeInTheDocument();
    });

    it("switches to the other customer's texts when the selection changes", async () => {
      render(<DemoCallScreen />);
      await chooseCustomer(/Diya/);
      await screen.findByText("Code 482915");

      await chooseCustomer(/Aarav/);

      expect(await screen.findByText("Code 111222")).toBeVisible();
      expect(screen.queryByText("Code 482915")).not.toBeInTheDocument();
    });

    it("is hidden when the server reports the dev outbox is off", async () => {
      arrangeBackend({ devOutbox: false });
      render(<DemoCallScreen />);

      await chooseCustomer(/Diya/);

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
    });

    it("never requests the outbox when the config says it is off", async () => {
      arrangeBackend({ devOutbox: false });
      render(<DemoCallScreen />);

      await startCallAs(/Diya/);

      expect(apiGet).not.toHaveBeenCalledWith(expect.stringContaining("/dev/outbox"));
    });

    it("neither renders nor requests the outbox while the config is still loading", async () => {
      arrangeBackend();
      const customerPaths = vi.mocked(apiGet).getMockImplementation()!;
      vi.mocked(apiGet).mockImplementation((path: string) =>
        path === "/demo/config" ? new Promise(() => {}) : customerPaths(path),
      );
      render(<DemoCallScreen />);
      await vi.waitFor(() => expect(apiGet).toHaveBeenCalledWith("/demo/customers"));

      expect(screen.queryByRole("combobox", { name: "Calling as" })).not.toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
      expect(apiGet).not.toHaveBeenCalledWith(expect.stringContaining("/dev/outbox"));
    });

    it("hides the outbox without a request when the config flag is not exactly true", async () => {
      arrangeBackend({ config: { fakeProviders: true } });
      render(<DemoCallScreen />);

      await chooseCustomer(/Diya/);

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
      expect(apiGet).not.toHaveBeenCalledWith(expect.stringContaining("/dev/outbox"));
    });

    it("still hides the panel on a 404 when the config says it is on", async () => {
      arrangeBackend();
      outboxStatus = 404;
      render(<DemoCallScreen />);

      await chooseCustomer(/Diya/);

      await vi.waitFor(() => expect(apiGet).toHaveBeenCalledWith(expect.stringContaining("/dev/outbox")));
      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
    });
  });
});
