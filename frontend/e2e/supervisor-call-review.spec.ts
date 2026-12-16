import { expect, test, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";

async function placeDemoCallAs(page: Page, customerName: string, answer: string) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: new RegExp(customerName) }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText("Call in progress")).toBeVisible();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
  await page.getByLabel(/Say as the customer/).fill(answer);
  await page.getByRole("button", { name: "Send" }).click();
}

async function signInAsSupervisor(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("a visitor who is not signed in is sent to the sign-in page", async ({ page }) => {
  await page.goto("/calls");

  await expect(page).toHaveURL(/\/sign-in$/);
});

test("a failed sign-in shows one message whichever field was wrong", async ({ page }) => {
  const errorMessage = page.locator("#sign-in-error");
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(errorMessage).toHaveText("Incorrect email or password.");

  await page.getByLabel("Email").fill("nobody@novabank.example");
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(errorMessage).toHaveText("Incorrect email or password.");
  await expect(page).toHaveURL(/\/sign-in$/);
});

test("demo call screen blocks Start call until a customer is chosen", async ({ page }) => {
  await page.goto("/demo-call");

  await expect(page.getByRole("button", { name: "Start call" })).toBeDisabled();
  await expect(page.getByText("Choose who is calling before you start the call.")).toBeVisible();
});

test("the selector is locked with a reason while the call is live", async ({ page }) => {
  await placeDemoCallAs(page, "Rohan Deshmukh", "yes");

  await expect(page.getByRole("combobox", { name: "Calling as" })).toBeDisabled();
  await expect(page.getByText("Can't change who is calling during a call. Hang up first.")).toBeVisible();
});

test("a supervisor signs in, sees the demo call in the list and opens its transcript", async ({
  browser,
  page,
}) => {
  await placeDemoCallAs(page, "Aarav Mehta", "yes");
  await expect(page.getByText(AFTER_AGREEMENT)).toBeVisible();
  await page.getByRole("button", { name: "Hang up" }).click();
  await expect(page.getByText("Call ended")).toBeVisible();

  const supervisorPage = await (await browser.newContext()).newPage();
  await signInAsSupervisor(supervisorPage);
  await expect(supervisorPage).toHaveURL(/\/calls$/);

  const row = supervisorPage.getByRole("row", { name: /Aarav Mehta/ });
  await expect(row).toContainText("XXXX 4821");
  await expect(row).toContainText("Completed");
  await expect(row).not.toContainText("501200004821");

  await row.getByRole("link", { name: "Aarav Mehta" }).click();
  await expect(supervisorPage).toHaveURL(/\/calls\/[a-f0-9]+$/);
  const detail = supervisorPage.getByRole("region", { name: "Call detail" });
  await expect(detail.getByRole("heading", { name: "Aarav Mehta" })).toBeVisible();
  await expect(detail.getByText(CONSENT_WORDING_START)).toBeVisible();
  await expect(detail.getByText("CallPilot AI").first()).toBeVisible();
  await expect(detail.getByText("Customer", { exact: true })).toBeVisible();
  await expect(detail.getByText(AFTER_AGREEMENT)).toBeVisible();
});

test("a refused call appears as Consent refused with the handover line", async ({ browser, page }) => {
  await placeDemoCallAs(page, "Diya Kapoor", "no");
  await expect(page.getByText("I'll connect you to a person now.")).toBeVisible();
  await page.getByRole("button", { name: "Hang up" }).click();

  const supervisorPage = await (await browser.newContext()).newPage();
  await signInAsSupervisor(supervisorPage);

  await expect(supervisorPage.getByRole("row", { name: /Diya Kapoor/ })).toContainText("Consent refused");
});

test("signing out returns to the sign-in page and closes the dashboard", async ({ page }) => {
  await signInAsSupervisor(page);
  await expect(page).toHaveURL(/\/calls$/);

  await page.getByRole("button", { name: "Sign out" }).click();

  await expect(page).toHaveURL(/\/sign-in$/);
  await page.goto("/calls");
  await expect(page).toHaveURL(/\/sign-in$/);
});
