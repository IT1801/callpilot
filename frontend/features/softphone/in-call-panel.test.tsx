import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CallPhase, CallSocket } from "@/features/call/use-call-socket";
import type { DemoConfig, OutboxMessage } from "@/lib/api-schemas";
import { InCallPanel } from "./in-call-panel";

const outboxText: OutboxMessage = { id: 1, toMaskedPhone: "+91 ••••• 43210", body: "Code 482915", sentAt: "2026-12-24T06:30:00Z" };

function aCall(overrides: Partial<Omit<CallSocket, "connect">> = {}): Omit<CallSocket, "connect"> {
  return {
    phase: "live",
    transcript: [],
    errorMessage: null,
    callState: null,
    hasSentDtmf: false,
    hangUp: vi.fn(),
    sendFakeUtterance: vi.fn(),
    sendDtmf: vi.fn(),
    ...overrides,
  };
}

function renderPanel(
  call = aCall(),
  { config = { fakeProviders: true, devOutbox: true } as DemoConfig, outboxMessages = null as OutboxMessage[] | null } = {},
) {
  const onDone = vi.fn();
  render(<InCallPanel call={call} config={config} outboxMessages={outboxMessages} onDone={onDone} />);
  return { onDone };
}

describe("InCallPanel", () => {
  describe("tier badge", () => {
    it("shows no tier before the server reports one", () => {
      renderPanel(aCall({ callState: null }));

      expect(screen.queryByText(/^T[012] /)).not.toBeInTheDocument();
    });

    it.each([
      ["T0", "T0 Unverified"],
      ["T1", "T1 Basic"],
      ["T2", "T2 Verified"],
    ] as const)("shows %s as '%s'", (tier, label) => {
      renderPanel(aCall({ callState: { tier, awaitingPasscode: false } }));

      expect(screen.getByText(label)).toBeInTheDocument();
    });
  });

  describe("keypad", () => {
    it("shows the keypad when the server is waiting for the passcode", () => {
      renderPanel(aCall({ callState: { tier: "T1", awaitingPasscode: true } }));

      expect(screen.getByRole("group", { name: "Passcode keypad" })).toBeInTheDocument();
    });

    it("hides the keypad when the server is not waiting for a passcode", () => {
      renderPanel(aCall({ callState: { tier: "T2", awaitingPasscode: false } }));

      expect(screen.queryByRole("group", { name: "Passcode keypad" })).not.toBeInTheDocument();
    });

    it("sends the six digits typed on the keypad", async () => {
      const call = aCall({ callState: { tier: "T1", awaitingPasscode: true } });
      renderPanel(call);

      await userEvent.keyboard("482915{Enter}");

      expect(call.sendDtmf).toHaveBeenCalledWith("482915");
    });

    it("tells the borrower the digits were sent", () => {
      renderPanel(aCall({ hasSentDtmf: true }));

      expect(screen.getByText("DTMF sent")).toBeInTheDocument();
    });
  });

  describe("text messages", () => {
    it("shows the dev outbox when it is given messages", () => {
      renderPanel(aCall(), { outboxMessages: [outboxText] });

      expect(screen.getByRole("region", { name: "Text messages" })).toHaveTextContent("Code 482915");
    });

    it("shows the dev outbox, empty, when there are no texts yet", () => {
      renderPanel(aCall(), { outboxMessages: [] });

      expect(screen.getByRole("region", { name: "Text messages" })).toHaveTextContent("No texts have been sent");
    });

    it("hides the dev outbox when it is not available", () => {
      renderPanel(aCall(), { outboxMessages: null });

      expect(screen.queryByRole("region", { name: "Text messages" })).not.toBeInTheDocument();
    });
  });

  describe("saying something as the customer", () => {
    const sayBox = () => screen.queryByLabelText(/Say as the customer/);

    it("offers the test-mode form on a live call with fake providers", () => {
      renderPanel(aCall({ phase: "live" }), { config: { fakeProviders: true, devOutbox: false } });

      expect(sayBox()).toBeInTheDocument();
    });

    it("never offers the test-mode form with real providers", () => {
      renderPanel(aCall({ phase: "live" }), { config: { fakeProviders: false, devOutbox: false } });

      expect(sayBox()).not.toBeInTheDocument();
    });

    it.each<CallPhase>(["connecting", "ended", "error"])("does not offer the test-mode form while the call is %s", (phase) => {
      renderPanel(aCall({ phase }));

      expect(sayBox()).not.toBeInTheDocument();
    });

    it("sends what was typed as the customer", async () => {
      const call = aCall();
      renderPanel(call);

      await userEvent.type(screen.getByLabelText(/Say as the customer/), "yes it's me");
      await userEvent.click(screen.getByRole("button", { name: "Send" }));

      expect(call.sendFakeUtterance).toHaveBeenCalledWith("yes it's me");
    });
  });

  describe("call status and actions", () => {
    it.each([
      ["connecting", "Connecting…"],
      ["live", "On a call with Nova Bank"],
      ["ended", "Call ended"],
    ] as const)("says '%2$s' while the call is %1$s", (phase, text) => {
      renderPanel(aCall({ phase }));

      expect(screen.getByRole("status")).toHaveTextContent(text);
    });

    it("shows the failure message instead of the phase when the call could not start", () => {
      renderPanel(aCall({ phase: "error", errorMessage: "Couldn't start the call." }));

      expect(screen.getByText("Couldn't start the call.")).toBeInTheDocument();
      expect(screen.queryByText("Call could not start")).not.toBeInTheDocument();
    });

    it("hangs up when Hang up is pressed during the call", async () => {
      const call = aCall({ phase: "live" });
      renderPanel(call);

      await userEvent.click(screen.getByRole("button", { name: "Hang up" }));

      expect(call.hangUp).toHaveBeenCalledTimes(1);
    });

    it.each<CallPhase>(["ended", "error"])("offers Done instead of Hang up once the call is %s", async (phase) => {
      const { onDone } = renderPanel(aCall({ phase }));
      expect(screen.queryByRole("button", { name: "Hang up" })).not.toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: "Done" }));

      expect(onDone).toHaveBeenCalledTimes(1);
    });
  });

  describe("transcript", () => {
    it("says the conversation appears once the call starts, while there are no lines", () => {
      renderPanel(aCall({ transcript: [] }));

      expect(screen.getByText("The conversation appears here once the call starts.")).toBeInTheDocument();
    });
  });
});
