import { expect, test, type Browser, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";
const COULD_NOT_VERIFY = "I'm sorry, I couldn't verify you. I'll connect you to a person now.";
const PHONE_VIEWPORT = { width: 375, height: 812 };

// Ishita blocks her one active debit card; Aarav fails his date of birth. This file sorts after every other spec on
// purpose: the earlier specs match call and escalation rows by customer name, and these calls would add rows for both.
const ISHITA = "Ishita Banerjee";
const ISHITA_DATE_OF_BIRTH = "1994-11-30";
const ISHITA_ACCOUNT_LAST_FOUR = "9918";
const ISHITA_CARD_LAST_FOUR = "8847";
const AARAV = "Aarav Mehta";
const AARAV_WRONG_DATE_OF_BIRTH = "1988-04-13";
const AARAV_ACCOUNT_LAST_FOUR = "4821";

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

async function hangUp(page: Page) {
  await page.getByRole("button", { name: "Hang up" }).click();
  await expect(page.getByText("Call ended")).toBeVisible();
}

async function blockIshitasLostCard(page: Page): Promise<string> {
  await startCallAs(page, ISHITA);
  await sayAndWaitForReply(page, "I lost my debit card");
  const textsBefore = await passcodeTexts(page).count();
  await sayAndWaitForReply(page, `my date of birth is ${ISHITA_DATE_OF_BIRTH} and my account ends ${ISHITA_ACCOUNT_LAST_FOUR}`);
  const keypad = page.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(page, textsBefore);
  await keypad.focus();
  await page.keyboard.type(passcode);
  await page.keyboard.press("Enter");
  await expect(page.getByText("T2 Verified")).toBeVisible();
  await expect(page.getByText(`I can see your debit card ending ${ISHITA_CARD_LAST_FOUR}. Shall I block it?`)).toBeVisible();
  await say(page, "yes");
  const actionCard = page.getByTestId("card-blocked-action");
  await expect(actionCard).toBeVisible({ timeout: 15_000 });
  const reference = (await actionCard.getByText(/^REF-[A-Z0-9]+$/).textContent()) ?? "";
  await hangUp(page);
  return reference;
}

async function failAaravsVerification(page: Page) {
  await startCallAs(page, AARAV);
  await sayAndWaitForReply(page, "I lost my debit card");
  await say(page, `my date of birth is ${AARAV_WRONG_DATE_OF_BIRTH} and my account ends ${AARAV_ACCOUNT_LAST_FOUR}`);
  await expect(page.getByText(COULD_NOT_VERIFY)).toBeVisible();
  await hangUp(page);
}

async function openCardSecurityAsSupervisor(browser: Browser, viewport = { width: 1280, height: 800 }): Promise<Page> {
  const context = await browser.newContext({ viewport });
  openContexts.push(context);
  const page = await context.newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
  if (viewport.width < 768) await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Card security" }).click();
  await expect(page.getByRole("heading", { name: "Card security", level: 1 })).toBeVisible();
  return page;
}

// The row's link stretches over it, so Playwright's own click on a cell would be refused as "intercepted"; a real
// pointer press on the cell's centre is what a person does.
async function pressCentreOf(page: Page, target: Locator) {
  const box = await target.boundingBox();
  await page.mouse.click(box!.x + box!.width / 2, box!.y + box!.height / 2);
}

test.describe.configure({ mode: "serial" });

let blockReference = "";

test("a call that blocks a lost card and a call that fails verification are placed", async ({ page }) => {
  blockReference = await blockIshitasLostCard(page);
  expect(blockReference).toMatch(/^REF-[A-Z0-9]{8}$/);

  await failAaravsVerification(page);
});

test("a supervisor sees the block on the Card blocks tab and opens its call from the row", async ({ browser }) => {
  const supervisor = await openCardSecurityAsSupervisor(browser);
  await expect(supervisor).toHaveURL(/\/card-security$/);
  await expect(supervisor.getByRole("tab", { name: "Card blocks" })).toHaveAttribute("aria-selected", "true");

  const row = supervisor.getByRole("row", { name: new RegExp(blockReference) });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText(ISHITA);
  await expect(row).toContainText(`Debit ending ${ISHITA_CARD_LAST_FOUR}`);
  await expect(row).toContainText("Lost");
  await expect(row.getByText(blockReference)).toHaveClass(/font-mono/);
  await expect(row.getByText(/^\d{2}:\d{2}:\d{2}$/)).toBeVisible();
  await expect(row).not.toContainText("501200009918");
  await expect(row).not.toContainText(ISHITA_DATE_OF_BIRTH);

  await pressCentreOf(supervisor, row.getByText(`Debit ending ${ISHITA_CARD_LAST_FOUR}`));

  await expect(supervisor).toHaveURL(/\/calls\/[a-f0-9]+$/);
  const actionCard = supervisor.getByTestId("card-blocked-action");
  await expect(actionCard).toBeVisible();
  await expect(actionCard.getByText(blockReference)).toBeVisible();
});

test("a supervisor sees the failed verification on its tab and opens its call from the row", async ({ browser }) => {
  const supervisor = await openCardSecurityAsSupervisor(browser);

  await supervisor.getByRole("tab", { name: "Failed verification attempts" }).click();

  await expect(supervisor.getByRole("tab", { name: "Failed verification attempts" })).toHaveAttribute("aria-selected", "true");
  const row = supervisor.getByRole("row", { name: new RegExp(AARAV) }).first();
  await expect(row).toBeVisible();
  await expect(row).toContainText("Card block");
  await expect(row).toContainText("Date of birth and digits");
  await expect(row).not.toContainText(AARAV_WRONG_DATE_OF_BIRTH);
  await expect(row).not.toContainText("501200004821");

  await pressCentreOf(supervisor, row.getByText("Date of birth and digits"));

  await expect(supervisor).toHaveURL(/\/calls\/[a-f0-9]+$/);
  await expect(supervisor.getByRole("region", { name: "Call detail" }).getByRole("heading", { name: AARAV })).toBeVisible();
});

test("the tabs and the rows can be used from the keyboard alone", async ({ browser }) => {
  const supervisor = await openCardSecurityAsSupervisor(browser);
  const blocksTab = supervisor.getByRole("tab", { name: "Card blocks" });
  const failedTab = supervisor.getByRole("tab", { name: "Failed verification attempts" });

  await blocksTab.focus();
  await supervisor.keyboard.press("ArrowRight");
  await expect(failedTab).toBeFocused();
  await expect(failedTab).toHaveAttribute("aria-selected", "true");
  await supervisor.keyboard.press("Home");
  await expect(blocksTab).toBeFocused();
  await supervisor.keyboard.press("End");
  await expect(failedTab).toBeFocused();

  const firstRowLink = supervisor.getByRole("row").nth(1).getByRole("link");
  await expect(firstRowLink).toBeVisible();
  await supervisor.keyboard.press("Tab");
  await expect(firstRowLink).toBeFocused();
  await supervisor.keyboard.press("Enter");
  await expect(supervisor).toHaveURL(/\/calls\/[a-f0-9]+$/);
});

test("on a 375 px phone the rows are stacked cards that open the call from anywhere on them", async ({ browser }) => {
  const supervisor = await openCardSecurityAsSupervisor(browser, PHONE_VIEWPORT);

  const card = supervisor.getByRole("row", { name: new RegExp(blockReference) });
  await expect(card).toBeVisible();
  expect(await card.evaluate((row) => getComputedStyle(row).display)).toBe("flex");
  expect(await supervisor.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(PHONE_VIEWPORT.width);
  const headingsBox = await supervisor.locator("thead").boundingBox();
  expect(headingsBox === null || (headingsBox.width <= 1 && headingsBox.height <= 1)).toBe(true);

  await pressCentreOf(supervisor, card.getByText(blockReference));
  await expect(supervisor).toHaveURL(/\/calls\/[a-f0-9]+$/);
});
