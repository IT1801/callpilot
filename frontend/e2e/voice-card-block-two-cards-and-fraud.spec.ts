import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";
const CONNECTING_TO_PERSON = "Of course. I'll connect you to a person now.";

// This file sorts after every other spec on purpose. Earlier specs match call and escalation rows by customer name
// (strict locators for Aarav, Diya and Ishita), and these calls add rows for Aarav and Karan. Aarav's two cards and
// Karan's one are untouched by every other spec (Ishita's and Diya's cards are blocked earlier), so neither call
// depends on what ran before. Supervisor contexts are closed after each test because an open dashboard counts as free.
const AARAV = "Aarav Mehta";
const AARAV_DATE_OF_BIRTH = "1988-04-12";
const AARAV_ACCOUNT_LAST_FOUR = "4821";
const AARAV_DEBIT_LAST_FOUR = "3052";
const AARAV_CREDIT_LAST_FOUR = "7716";
const KARAN = "Karan Malhotra";
const KARAN_DATE_OF_BIRTH = "1979-07-18";
const KARAN_ACCOUNT_LAST_FOUR = "5507";
const KARAN_CARD_LAST_FOUR = "9031";

const openContexts: BrowserContext[] = [];

test.afterEach(async () => {
  await Promise.all(openContexts.splice(0).map((context) => context.close()));
});

async function say(page: Page, text: string) {
  await page.getByLabel(/Say as the customer/).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
}

async function sayAndWaitForReply(page: Page, text: string) {
  const agentLines = page.getByRole("log", { name: "Call transcript" }).getByText("CallPilot AI", { exact: true });
  const linesBefore = await agentLines.count();
  await say(page, text);
  await expect(agentLines).toHaveCount(linesBefore + 1);
}

async function startCallAs(page: Page, customerName: string) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: new RegExp(customerName) }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
  await say(page, "yes");
  await expect(page.getByText(AFTER_AGREEMENT)).toBeVisible();
}

async function verifyWithTextedCode(page: Page, dateOfBirth: string, accountLastFour: string) {
  const textsBefore = await passcodeTexts(page).count();
  await sayAndWaitForReply(page, `my date of birth is ${dateOfBirth} and my account ends ${accountLastFour}`);
  const keypad = page.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(page, textsBefore);
  await keypad.focus();
  await page.keyboard.type(passcode);
  await page.keyboard.press("Enter");
  await expect(page.getByText("T2 Verified")).toBeVisible();
}

async function signInAsSupervisorOnEscalations(browser: Browser): Promise<Page> {
  const context = await browser.newContext();
  openContexts.push(context);
  const page = await context.newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
  await page.getByRole("link", { name: "Escalations" }).click();
  await expect(page.getByRole("heading", { name: "Escalations", level: 1 })).toBeVisible();
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeHidden();
  return page;
}

test("Aarav blocks both his cards in one go: the action card lists both under one reference and the text confirms them", async ({
  page,
}) => {
  await startCallAs(page, AARAV);
  await sayAndWaitForReply(page, "I lost my card");
  await verifyWithTextedCode(page, AARAV_DATE_OF_BIRTH, AARAV_ACCOUNT_LAST_FOUR);

  const listing = page.getByText(/You have these active cards: .*Which one would you like to block, or shall I block all of them\?/);
  await expect(listing).toContainText(`debit card ending ${AARAV_DEBIT_LAST_FOUR}`);
  await expect(listing).toContainText(`credit card ending ${AARAV_CREDIT_LAST_FOUR}`);
  await expect(page.getByTestId("card-blocked-action")).toHaveCount(0);

  await sayAndWaitForReply(page, "both");
  await expect(page.getByText(/Shall I block both cards, your credit card ending/)).toBeVisible();
  await expect(page.getByTestId("card-blocked-action")).toHaveCount(0);
  await say(page, "yes");

  const actionCard = page.getByTestId("card-blocked-action");
  await expect(actionCard).toHaveCount(1, { timeout: 15_000 });
  await expect(actionCard.getByText(`Debit card ending ${AARAV_DEBIT_LAST_FOUR}`)).toBeVisible();
  await expect(actionCard.getByText(`Credit card ending ${AARAV_CREDIT_LAST_FOUR}`)).toBeVisible();
  await expect(actionCard.getByText(/^REF-[A-Z0-9]+$/)).toHaveCount(1);
  const reference = (await actionCard.getByText(/^REF-[A-Z0-9]+$/).textContent()) ?? "";
  expect(reference).toMatch(/^REF-[A-Z0-9]{8}$/);
  await expect(actionCard.getByRole("button")).toHaveCount(1);
  await expect(page.getByText(/are now blocked\. Your reference is /)).toBeVisible();

  const confirmation = page
    .getByRole("region", { name: "Text messages" })
    .getByText(/^Nova Bank: your .+ card ending .+ were blocked at/);
  await expect(confirmation).toBeVisible({ timeout: 15_000 });
  await expect(confirmation).toContainText(`debit card ending ${AARAV_DEBIT_LAST_FOUR}`);
  await expect(confirmation).toContainText(`credit card ending ${AARAV_CREDIT_LAST_FOUR}`);
  await expect(confirmation).toContainText("were blocked at");
  await expect(confirmation).toContainText(/ IST\./);
  await expect(confirmation).toContainText(reference);
  await expect(confirmation).not.toContainText(/\d{7,}/);
});

test("a suspected-fraud block followed by accepting the person offer puts an urgent Suspected fraud escalation in front of a supervisor, with the card shown as blocked", async ({
  browser,
  page,
}) => {
  const supervisor = await signInAsSupervisorOnEscalations(browser);
  await startCallAs(page, KARAN);
  await sayAndWaitForReply(page, "someone is using my card");
  await verifyWithTextedCode(page, KARAN_DATE_OF_BIRTH, KARAN_ACCOUNT_LAST_FOUR);
  await expect(page.getByText(`I can see your debit card ending ${KARAN_CARD_LAST_FOUR}. Shall I block it?`)).toBeVisible();

  await say(page, "yes");
  await expect(page.getByTestId("card-blocked-action")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/would you like me to connect you to a person to look at your recent transactions/)).toBeVisible();
  await say(page, "yes");
  await expect(page.getByText(CONNECTING_TO_PERSON)).toBeVisible();

  // Earlier Karan escalations were left as "Callback needed"; the one still waiting is this call's.
  const card = supervisor
    .getByRole("button", { name: new RegExp(KARAN) })
    .filter({ hasText: "Urgent" })
    .filter({ hasNotText: "Callback needed" });
  await expect(card).toBeVisible({ timeout: 15_000 });
  await card.click();

  const packet = supervisor.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByText("Urgent")).toBeVisible();
  const cardBlock = packet.getByRole("heading", { name: "Card block" }).locator("..");
  await expect(cardBlock).toContainText("Suspected fraud");
  await expect(cardBlock).toContainText("Card blocked");
  await expect(cardBlock).not.toContainText("Card not blocked");
});
