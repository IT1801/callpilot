import { expect, test, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

async function signInAsSupervisor(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
}

const themeOption = (page: Page, name: "Light" | "Dark" | "System") =>
  page.getByRole("group", { name: "Colour theme" }).getByRole("button", { name });

test("a supervisor's dark mode choice survives a reload and moving between pages", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signInAsSupervisor(page);
  await expect(page.locator("html")).not.toHaveClass(/dark/);

  await themeOption(page, "Dark").click();

  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(themeOption(page, "Dark")).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => localStorage.getItem("callpilot-theme"))).toBe("dark");

  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(themeOption(page, "Dark")).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("link", { name: "Escalations" }).click();
  await expect(page).toHaveURL(/\/escalations$/);
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("choosing System follows the operating system's colour scheme as it changes", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await signInAsSupervisor(page);

  await themeOption(page, "Dark").click();
  await themeOption(page, "System").click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);

  await page.emulateMedia({ colorScheme: "dark" });

  await expect(page.locator("html")).toHaveClass(/dark/);
  await themeOption(page, "Light").click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});
