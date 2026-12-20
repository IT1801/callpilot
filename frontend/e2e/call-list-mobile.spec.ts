import { expect, test, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";
const PHONE_VIEWPORT = { width: 375, height: 812 };

async function placeAndEndDemoCallAs(page: Page, customerName: string) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: new RegExp(customerName) }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
  await page.getByLabel(/Say as the customer/).fill("yes");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText(AFTER_AGREEMENT)).toBeVisible();
  await page.getByRole("button", { name: "Hang up" }).click();
  await expect(page.getByText("Call ended")).toBeVisible();
}

test("on a 375 px phone each call is a stacked card that opens the call from anywhere on it", async ({ browser, page }) => {
  await placeAndEndDemoCallAs(page, "Karan Malhotra");
  const phone = await browser.newContext({ viewport: PHONE_VIEWPORT });
  const supervisor = await phone.newPage();
  await supervisor.goto("/sign-in");
  await supervisor.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await supervisor.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await supervisor.getByRole("button", { name: "Sign in" }).click();
  await expect(supervisor).toHaveURL(/\/calls$/);

  const card = supervisor.getByRole("row", { name: /Karan Malhotra/ }).first();
  await expect(card).toBeVisible();
  await expect(card).toContainText("Completed");
  await expect(card).toContainText(/XXXX \d{4}/);
  await expect(card).toContainText(/\d{2}:\d{2}:\d{2}/);
  expect(await card.evaluate((row) => getComputedStyle(row).display)).toBe("flex");
  expect(await supervisor.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(PHONE_VIEWPORT.width);

  const headingsBox = await supervisor.locator("thead").boundingBox();
  expect(headingsBox === null || (headingsBox.width <= 1 && headingsBox.height <= 1)).toBe(true);

  const account = await card.getByText(/XXXX \d{4}/).boundingBox();
  await supervisor.mouse.click(account!.x + account!.width / 2, account!.y + account!.height / 2);
  await expect(supervisor).toHaveURL(/\/calls\/[a-f0-9]+$/);
  await phone.close();
});

test("on a desktop screen the calls stay in one table row with the customer name titled for when it truncates", async ({ browser, page }) => {
  await placeAndEndDemoCallAs(page, "Karan Malhotra");
  const desktop = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const supervisor = await desktop.newPage();
  await supervisor.goto("/sign-in");
  await supervisor.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await supervisor.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await supervisor.getByRole("button", { name: "Sign in" }).click();
  await expect(supervisor).toHaveURL(/\/calls$/);

  const row = supervisor.getByRole("row", { name: /Karan Malhotra/ }).first();

  expect(await row.evaluate((element) => getComputedStyle(element).display)).toBe("table-row");
  await expect(row.getByRole("link", { name: "Karan Malhotra" })).toHaveAttribute("title", "Karan Malhotra");
  await expect(supervisor.getByRole("columnheader", { name: "Customer" })).toBeVisible();
  await desktop.close();
});
