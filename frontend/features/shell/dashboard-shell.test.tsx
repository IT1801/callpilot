import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardShell } from "./dashboard-shell";

const replace = vi.fn();
const apiGet = vi.fn();
const apiPost = vi.fn();
let pathname = "/calls";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
  apiPost: (...args: unknown[]) => apiPost(...args),
}));

function renderAt(path: string) {
  pathname = path;
  render(
    <DashboardShell>
      <p>page content</p>
    </DashboardShell>,
  );
  return screen.getByRole("navigation", { name: "Primary" });
}

function currentLinks(nav: HTMLElement): string[] {
  return Array.from(nav.querySelectorAll('a[aria-current="page"]')).map((link) => link.textContent ?? "");
}

describe("dashboard shell navigation", () => {
  beforeEach(() => {
    replace.mockReset();
    apiGet.mockReset().mockResolvedValue({ id: 1, name: "Priya Nair", email: "priya.nair@novabank.example" });
    apiPost.mockReset().mockResolvedValue(undefined);
  });

  it("links to the call list and the escalation inbox", () => {
    const nav = renderAt("/calls");

    expect(nav.querySelector('a[href="/calls"]')).toHaveTextContent("Calls");
    expect(nav.querySelector('a[href="/escalations"]')).toHaveTextContent("Escalations");
  });

  it("links to Campaigns", () => {
    const nav = renderAt("/calls");

    expect(nav.querySelector('a[href="/campaigns"]')).toHaveTextContent("Campaigns");
  });

  it("marks Campaigns as the current page on the campaign list", () => {
    expect(currentLinks(renderAt("/campaigns"))).toEqual(["Campaigns"]);
  });

  it("keeps Campaigns current on the new campaign page", () => {
    expect(currentLinks(renderAt("/campaigns/new"))).toEqual(["Campaigns"]);
  });

  it("keeps Campaigns current on a single campaign's page", () => {
    expect(currentLinks(renderAt("/campaigns/abc123"))).toEqual(["Campaigns"]);
  });

  it("links to Card security", () => {
    const nav = renderAt("/calls");

    expect(nav.querySelector('a[href="/card-security"]')).toHaveTextContent("Card security");
  });

  it("marks Card security as the current page on the card security page", () => {
    expect(currentLinks(renderAt("/card-security"))).toEqual(["Card security"]);
  });

  it("does not mark Card security as current on a similarly named path", () => {
    expect(currentLinks(renderAt("/card-security-archive"))).toEqual([]);
  });

  it("marks Escalations as the current page on the inbox", () => {
    expect(currentLinks(renderAt("/escalations"))).toEqual(["Escalations"]);
  });

  it("marks Calls as the current page on the call list", () => {
    expect(currentLinks(renderAt("/calls"))).toEqual(["Calls"]);
  });

  it("keeps Calls current on a single call's page", () => {
    expect(currentLinks(renderAt("/calls/abc123"))).toEqual(["Calls"]);
  });

  it("does not mark a similarly named path as current", () => {
    expect(currentLinks(renderAt("/escalations-archive"))).toEqual([]);
  });

  it("marks nothing current outside the dashboard sections", () => {
    expect(currentLinks(renderAt("/demo-call"))).toEqual([]);
  });

  it("shows the page content and a skip link to it", () => {
    renderAt("/calls");

    expect(screen.getByText("page content")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute("href", "#main");
  });

  it("offers the menu button and the theme choice in the header", () => {
    renderAt("/calls");

    expect(screen.getByRole("button", { name: "Open menu" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Colour theme" })).toBeInTheDocument();
  });

  it("shows the signed-in supervisor's name", async () => {
    renderAt("/calls");

    expect(await screen.findByText("Priya Nair")).toBeInTheDocument();
  });

  it("signs the supervisor out and returns to the sign-in page", async () => {
    renderAt("/calls");

    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(apiPost).toHaveBeenCalledWith("/auth/sign-out");
    expect(replace).toHaveBeenCalledWith("/sign-in");
  });
});
