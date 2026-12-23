import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { aCardBlockRow, aFailedAttemptRow } from "./card-security-fixtures";
import { CardSecurityTabs } from "./card-security-tabs";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

function answerEndpoints() {
  apiGet.mockImplementation(async (path: string) => {
    if (path === "/card-security/blocks") return [aCardBlockRow({ customerName: "Aarav Mehta" })];
    if (path === "/card-security/failed-verifications") return [aFailedAttemptRow({ customerName: "Diya Nair" })];
    throw new Error(`unexpected request ${path}`);
  });
}

const blocksTab = () => screen.getByRole("tab", { name: "Card blocks" });
const failedTab = () => screen.getByRole("tab", { name: "Failed verification attempts" });

async function renderTabs() {
  answerEndpoints();
  render(<CardSecurityTabs />);
  await screen.findByRole("link", { name: "Aarav Mehta" });
}

describe("card security tabs", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("titles the page Card security", async () => {
    await renderTabs();

    expect(screen.getByRole("heading", { level: 1, name: "Card security" })).toBeInTheDocument();
  });

  it("offers the two tabs in a labelled tablist, Card blocks first", async () => {
    await renderTabs();

    const tabs = within(screen.getByRole("tablist", { name: "Card security" })).getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual(["Card blocks", "Failed verification attempts"]);
  });

  it("opens on Card blocks with that tab selected and the other not", async () => {
    await renderTabs();

    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
    expect(failedTab()).toHaveAttribute("aria-selected", "false");
  });

  it("wires the selected tab and its panel to each other", async () => {
    await renderTabs();

    const panel = screen.getByRole("tabpanel");
    expect(blocksTab().getAttribute("aria-controls")).toBe(panel.id);
    expect(panel.getAttribute("aria-labelledby")).toBe(blocksTab().id);
    expect(panel).toHaveAccessibleName("Card blocks");
  });

  it("makes only the selected tab a Tab stop", async () => {
    await renderTabs();

    expect(blocksTab()).toHaveAttribute("tabindex", "0");
    expect(failedTab()).toHaveAttribute("tabindex", "-1");
  });

  it("moves the tab stop to the newly selected tab", async () => {
    await renderTabs();

    await userEvent.click(failedTab());

    expect(failedTab()).toHaveAttribute("tabindex", "0");
    expect(blocksTab()).toHaveAttribute("tabindex", "-1");
  });

  it("shows the failed attempts and rewires the panel when the second tab is clicked", async () => {
    await renderTabs();

    await userEvent.click(failedTab());

    expect(await screen.findByRole("link", { name: "Diya Nair" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Aarav Mehta" })).not.toBeInTheDocument();
    expect(screen.getByRole("tabpanel")).toHaveAccessibleName("Failed verification attempts");
    expect(failedTab()).toHaveAttribute("aria-selected", "true");
  });

  it("shows exactly one panel at a time", async () => {
    await renderTabs();

    expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
  });
});

describe("card security tab keyboard", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("selects and focuses the next tab on ArrowRight", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.keyboard("{ArrowRight}");

    expect(failedTab()).toHaveFocus();
    expect(failedTab()).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("link", { name: "Diya Nair" })).toBeInTheDocument();
  });

  it("wraps from the last tab to the first on ArrowRight", async () => {
    await renderTabs();
    await userEvent.click(failedTab());

    await userEvent.keyboard("{ArrowRight}");

    expect(blocksTab()).toHaveFocus();
    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
  });

  it("selects and focuses the previous tab on ArrowLeft", async () => {
    await renderTabs();
    await userEvent.click(failedTab());

    await userEvent.keyboard("{ArrowLeft}");

    expect(blocksTab()).toHaveFocus();
    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
  });

  it("wraps from the first tab to the last on ArrowLeft", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.keyboard("{ArrowLeft}");

    expect(failedTab()).toHaveFocus();
    expect(failedTab()).toHaveAttribute("aria-selected", "true");
  });

  it("jumps to the last tab on End", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.keyboard("{End}");

    expect(failedTab()).toHaveFocus();
    expect(failedTab()).toHaveAttribute("aria-selected", "true");
  });

  it("jumps to the first tab on Home", async () => {
    await renderTabs();
    await userEvent.click(failedTab());

    await userEvent.keyboard("{Home}");

    expect(blocksTab()).toHaveFocus();
    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
  });

  it("stays on the first tab when Home is pressed there", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.keyboard("{Home}");

    expect(blocksTab()).toHaveFocus();
    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
  });

  it("ignores keys that are not tab navigation", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.keyboard("{ArrowDown}a");

    expect(blocksTab()).toHaveFocus();
    expect(blocksTab()).toHaveAttribute("aria-selected", "true");
  });

  it("moves from the selected tab into the panel's first link on Tab", async () => {
    await renderTabs();
    blocksTab().focus();

    await userEvent.tab();

    expect(screen.getByRole("link", { name: "Aarav Mehta" })).toHaveFocus();
  });
});

describe("card security lazy panels", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("loads only the card blocks until the other tab is opened", async () => {
    await renderTabs();

    expect(apiGet.mock.calls.map(([path]) => path)).toEqual(["/card-security/blocks"]);
  });

  it("loads the failed attempts when their tab is opened", async () => {
    await renderTabs();

    await userEvent.click(failedTab());
    await screen.findByRole("link", { name: "Diya Nair" });

    expect(apiGet.mock.calls.map(([path]) => path)).toEqual(["/card-security/blocks", "/card-security/failed-verifications"]);
  });

  it("does not load the failed attempts when the selected tab is pressed again", async () => {
    await renderTabs();

    await userEvent.click(blocksTab());

    expect(apiGet).toHaveBeenCalledTimes(1);
  });

  it("keeps a failing panel's error inside that panel so the other tab still works", async () => {
    apiGet.mockImplementation(async (path: string) => {
      if (path === "/card-security/blocks") throw new Error("boom");
      return [aFailedAttemptRow({ customerName: "Diya Nair" })];
    });
    render(<CardSecurityTabs />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load card blocks");

    await userEvent.click(failedTab());

    expect(await screen.findByRole("link", { name: "Diya Nair" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
