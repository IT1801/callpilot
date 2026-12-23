import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MobileNav } from "./mobile-nav";

let pathname = "/calls";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));

function renderMenu(path = "/calls") {
  pathname = path;
  render(<MobileNav />);
  return screen.getByRole("button", { name: "Open menu" });
}

describe("mobile navigation menu", () => {
  beforeEach(() => {
    pathname = "/calls";
    document.addEventListener("click", (event) => event.preventDefault(), { capture: true, once: false });
  });

  it("starts closed, with the button offering to open it", () => {
    const button = renderMenu();

    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
  });

  it("points the button at the panel it controls", () => {
    const button = renderMenu();

    const panelId = button.getAttribute("aria-controls");
    expect(panelId).toBeTruthy();
    expect(document.getElementById(panelId!)).toContainElement(document.querySelector('a[href="/calls"]'));
  });

  it("opens the menu, relabels the button Close menu and marks it expanded", async () => {
    renderMenu();

    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    const button = screen.getByRole("button", { name: "Close menu" });
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeVisible();
  });

  it("closes the menu when the button is pressed again", async () => {
    const button = renderMenu();
    await userEvent.click(button);

    await userEvent.click(screen.getByRole("button", { name: "Close menu" }));

    expect(screen.getByRole("button", { name: "Open menu" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
  });

  it("moves focus to the first link when the menu opens", async () => {
    renderMenu();

    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    expect(screen.getByRole("link", { name: "Calls" })).toHaveFocus();
  });

  it("closes on Escape and returns focus to the menu button", async () => {
    renderMenu();
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    await userEvent.keyboard("{Escape}");

    const button = screen.getByRole("button", { name: "Open menu" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(button).toHaveFocus();
    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
  });

  it("does not steal focus when Escape is pressed while the menu is closed", () => {
    const button = renderMenu();

    button.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));

    expect(button).not.toHaveFocus();
  });

  it("closes when a link is chosen", async () => {
    renderMenu();
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    await userEvent.click(screen.getByRole("link", { name: "Escalations" }));

    expect(screen.getByRole("button", { name: "Open menu" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
  });

  it("marks the current page in the open menu", async () => {
    renderMenu("/escalations");
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    expect(screen.getByRole("link", { name: "Escalations" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Calls" })).not.toHaveAttribute("aria-current");
  });

  it("offers Card security in the open menu and marks it current on its page", async () => {
    renderMenu("/card-security");
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    const link = screen.getByRole("link", { name: "Card security" });
    expect(link).toHaveAttribute("href", "/card-security");
    expect(link).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Calls" })).not.toHaveAttribute("aria-current");
  });

  it("closes the menu when Card security is chosen", async () => {
    renderMenu();
    await userEvent.click(screen.getByRole("button", { name: "Open menu" }));

    await userEvent.click(screen.getByRole("link", { name: "Card security" }));

    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
  });
});
