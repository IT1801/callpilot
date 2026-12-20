import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { EscalationCard } from "@/lib/api-schemas";
import { anEscalationCard, anEscalationDetail } from "./escalation-fixtures";
import { EscalationInbox } from "./escalation-inbox";

const apiGet = vi.fn();
const acceptEscalation = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));
vi.mock("@/lib/use-server-events", () => ({ useServerEvents: () => ({ isConnected: true }) }));
vi.mock("@/features/takeover/takeover-api", () => ({
  acceptEscalation: (...args: unknown[]) => acceptEscalation(...args),
}));
vi.mock("@/features/takeover/supervisor-call-client", () => ({
  prepareSupervisorAudio: () => Promise.resolve({ release: () => {} }),
}));

const INBOX: EscalationCard[] = [
  anEscalationCard({ id: "esc-a", customerName: "Aarav Mehta" }),
  anEscalationCard({ id: "esc-b", customerName: "Diya Kapoor" }),
  anEscalationCard({ id: "esc-c", customerName: "Rohan Deshmukh" }),
];

async function renderInbox() {
  apiGet.mockImplementation((path: string) => {
    if (path === "/escalations") return Promise.resolve(INBOX);
    const id = path.replace("/escalations/", "");
    return Promise.resolve(anEscalationDetail({ ...(INBOX.find((card) => card.id === id) ?? {}), id }));
  });
  render(<EscalationInbox />);
  await screen.findByRole("button", { name: /Rohan Deshmukh/ });
}

const card = (name: string) => screen.getByRole("button", { name: new RegExp(name) });

async function selectedName(): Promise<string | undefined> {
  const current = document.querySelector('button[aria-current="true"]');
  return current?.textContent?.match(/Aarav Mehta|Diya Kapoor|Rohan Deshmukh/)?.[0];
}

describe("moving through the inbox with J and K", () => {
  beforeEach(() => {
    apiGet.mockReset();
    acceptEscalation.mockReset().mockRejectedValue(new Error("stop after accept is requested"));
  });

  it("selects the first card on J when nothing is selected, and focuses it", async () => {
    await renderInbox();

    await userEvent.keyboard("j");

    expect(await selectedName()).toBe("Aarav Mehta");
    expect(card("Aarav Mehta")).toHaveFocus();
  });

  it("selects the first card on K when nothing is selected", async () => {
    await renderInbox();

    await userEvent.keyboard("k");

    expect(await selectedName()).toBe("Aarav Mehta");
  });

  it("moves selection and focus to the next card on J", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));

    await userEvent.keyboard("j");

    expect(await selectedName()).toBe("Diya Kapoor");
    expect(card("Diya Kapoor")).toHaveFocus();
  });

  it("moves selection and focus to the previous card on K", async () => {
    await renderInbox();
    await userEvent.click(card("Rohan Deshmukh"));

    await userEvent.keyboard("k");

    expect(await selectedName()).toBe("Diya Kapoor");
    expect(card("Diya Kapoor")).toHaveFocus();
  });

  it("accepts a capital J as well", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));

    fireEvent.keyDown(document.body, { key: "J" });

    expect(await selectedName()).toBe("Diya Kapoor");
  });

  it("stops at the last card on J", async () => {
    await renderInbox();
    await userEvent.click(card("Rohan Deshmukh"));

    await userEvent.keyboard("j");

    expect(await selectedName()).toBe("Rohan Deshmukh");
  });

  it("stops at the first card on K", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));

    await userEvent.keyboard("k");

    expect(await selectedName()).toBe("Aarav Mehta");
  });

  it("opens the handover summary of the card it moves to", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));

    await userEvent.keyboard("j");

    expect(await screen.findByRole("heading", { name: "Diya Kapoor" })).toBeInTheDocument();
  });

  it("ignores J and K while typing in a text field", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();

    await userEvent.keyboard("jk");

    expect(await selectedName()).toBe("Aarav Mehta");
    expect(field).toHaveValue("jk");
    field.remove();
  });

  it("ignores J and K inside a dialog", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    const button = document.createElement("button");
    dialog.append(button);
    document.body.append(dialog);
    button.focus();

    await userEvent.keyboard("j");

    expect(await selectedName()).toBe("Aarav Mehta");
    dialog.remove();
  });

  it.each([["{Control>}j{/Control}"], ["{Meta>}j{/Meta}"], ["{Alt>}j{/Alt}"], ["{Shift>}j{/Shift}"]])(
    "ignores J pressed with a modifier (%s)",
    async (keys) => {
      await renderInbox();
      await userEvent.click(card("Aarav Mehta"));

      await userEvent.keyboard(keys);

      expect(await selectedName()).toBe("Aarav Mehta");
    },
  );

  it("ignores a held-down J so the selection does not race down the list", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));

    await userEvent.keyboard("{j>3/}");

    expect(await selectedName()).toBe("Diya Kapoor");
  });

  it("advertises the shortcuts on the list", async () => {
    await renderInbox();

    expect(screen.getAllByRole("list").find((list) => list.contains(card("Aarav Mehta")))).toHaveAttribute("aria-keyshortcuts", "J K");
  });
});

describe("accepting with A after moving with J", () => {
  beforeEach(() => {
    apiGet.mockReset();
    acceptEscalation.mockReset().mockRejectedValue(new Error("stop after accept is requested"));
  });

  it("accepts the escalation that J moved to", async () => {
    await renderInbox();
    await userEvent.click(card("Aarav Mehta"));
    await userEvent.keyboard("j");
    await screen.findByRole("button", { name: "Accept and take over" });

    await userEvent.keyboard("a");

    expect(acceptEscalation).toHaveBeenCalledWith("esc-b");
  });
});
