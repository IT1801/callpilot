import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const CONNECTING_TO_PERSON = "I'll connect you to a person now.";

// Each test uses its own customers so it cannot collide with the call-review spec sharing this database.
// A supervisor's open dashboard counts as "free", so every one opened here must be closed after its test.
const openSupervisorContexts: BrowserContext[] = [];

test.afterEach(async () => {
  await Promise.all(openSupervisorContexts.splice(0).map((context) => context.close()));
});

async function signInAsSupervisor(browser: Browser): Promise<Page> {
  const context = await browser.newContext();
  openSupervisorContexts.push(context);
  const page = await context.newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
  return page;
}

async function openInbox(page: Page) {
  await page.getByRole("link", { name: "Escalations" }).click();
  await expect(page).toHaveURL(/\/escalations$/);
  await expect(page.getByRole("heading", { name: "Escalations", level: 1 })).toBeVisible();
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeHidden();
}

async function startDemoCallAs(page: Page, customerName: string) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: new RegExp(customerName) }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText("Call in progress")).toBeVisible();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
}

async function say(page: Page, text: string) {
  await page.getByLabel(/Say as the customer/).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}

async function askForAPerson(page: Page, customerName: string) {
  await startDemoCallAs(page, customerName);
  await say(page, "yes");
  await expect(page.getByText("Thank you. How can I help you today?")).toBeVisible();
  await say(page, "I need to speak to a person");
  await expect(page.getByText(CONNECTING_TO_PERSON)).toBeVisible();
}

test("a new escalation appears without a refresh, is announced politely, and opens as a handover summary", async ({
  browser,
  page,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  await openInbox(supervisor);

  await askForAPerson(page, "Ishita Banerjee");

  const card = supervisor.getByRole("button", { name: /Ishita Banerjee/ });
  await expect(card).toBeVisible();
  await expect(card).toContainText("T0 Unverified");
  await expect(card).toContainText("XXXX 9918");
  await expect(card).toContainText("The caller asked to speak to a person.");
  await expect(card).toContainText("Waiting");
  await expect(card).toContainText(/Waiting 0\d:\d\d/);
  await expect(card).toContainText("New");
  await expect(supervisor.getByText("New escalation from Ishita Banerjee")).toHaveAttribute(
    "aria-live",
    "polite",
  );

  await expect(supervisor.getByText(/urgent/i)).toHaveCount(0);

  await card.click();

  const packet = supervisor.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByRole("heading", { name: "Ishita Banerjee" })).toBeVisible();
  await expect(packet.getByText("XXXX 9918")).toBeVisible();
  await expect(packet.getByText("Written by CallPilot AI")).toBeVisible();
  await expect(packet.getByRole("heading", { name: "Verification timeline" })).toBeVisible();
  await expect(packet.getByText("No verification checks were made on this call.")).toBeVisible();
  await expect(packet.getByText("Told the caller it is connecting them to a person", { exact: true })).toBeVisible();
  await expect(packet.getByText("I need to speak to a person")).toBeVisible();
  await expect(packet.getByRole("link", { name: "Open full transcript" })).toHaveAttribute("href", /\/calls\/[a-f0-9]+$/);
  await expect(packet.getByRole("heading", { name: "Suggested next step" })).toBeVisible();
  await expect(packet.getByRole("button", { name: "Accept and take over" })).toBeDisabled();
  await expect(packet.getByText("Taking over isn't available yet.")).toBeVisible();
  await expect(supervisor.locator("body")).not.toContainText("501200009918");
  await expect(card).not.toContainText("New");
});

test("the wait clock keeps counting, and when the caller hangs up the card changes to Callback needed on its own", async ({
  browser,
  page,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  await openInbox(supervisor);
  await askForAPerson(page, "Karan Malhotra");
  const card = supervisor.getByRole("button", { name: /Karan Malhotra/ });
  await card.click();
  await expect(card).toContainText("Waiting");
  await expect(card).toContainText(/Waiting 00:0[3-9]|Waiting 00:[1-5]\d/, { timeout: 15_000 });

  await page.getByRole("button", { name: "Hang up" }).click();

  await expect(card).toContainText("Callback needed");
  await expect(supervisor.getByRole("button", { name: "Accept and take over" })).toBeDisabled();
  await expect(supervisor.getByText("Caller has left the call")).toBeVisible();
});

test("with no supervisor on the dashboard the caller is promised a callback and the card says Callback needed", async ({
  browser,
  page,
}) => {
  await askForAPerson(page, "Rohan Deshmukh");
  await expect(page.getByText("We'll call you back as soon as we can.")).toBeVisible();

  const supervisor = await signInAsSupervisor(browser);
  await openInbox(supervisor);

  const card = supervisor.getByRole("button", { name: /Rohan Deshmukh/ });
  await expect(card).toContainText("Callback needed");
  await expect(card).toContainText("XXXX 2095");
});

test("a supervisor who signs out stops being counted as free", async ({ browser, page }) => {
  const supervisor = await signInAsSupervisor(browser);
  await openInbox(supervisor);
  await supervisor.getByRole("button", { name: "Sign out" }).click();
  await expect(supervisor).toHaveURL(/\/sign-in$/);

  await askForAPerson(page, "Ishita Banerjee");

  await expect(page.getByText("We'll call you back as soon as we can.")).toBeVisible();
});
