import { expect, test, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

const MIN_TOUCH_TARGET_PX = 56;
const AARAV_SPOKEN_DETAILS = "my date of birth is 12 April 1988 and the last four digits are 4821";
const PROMISE_AMOUNT_RUPEES = 5000;
const PROMISE_IN_DAYS = 7;
const OVERDUE_SINCE_DAYS_AGO = 30;
const IST_OFFSET_MS = 330 * 60 * 1000;
const MS_PER_DAY = 24 * 60 * 60 * 1000;

// The backend clock is shifted to midday on today's IST date (see playwright.config.ts), so "today" is the IST date now.
function istDate(daysFromToday: number): { iso: string; day: number; year: number } {
  const date = new Date(Date.now() + IST_OFFSET_MS + daysFromToday * MS_PER_DAY);
  return { iso: date.toISOString().slice(0, 10), day: date.getUTCDate(), year: date.getUTCFullYear() };
}

function borrowerCsv(customerId: string, loanId: string): string {
  const header = "customer_id,loan_id,overdue_amount,overdue_since,timezone";
  return `${header}\n${customerId},${loanId},36900.00,${istDate(-OVERDUE_SINCE_DAYS_AGO).iso},\n`;
}

async function signIn(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
}

async function createCampaignFor(page: Page, name: string, customerId: string, loanId: string) {
  await page.goto("/campaigns/new");
  await page.getByLabel("Campaign name").fill(name);
  await page.getByLabel("Borrower CSV file").setInputFiles({
    name: "borrowers.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(borrowerCsv(customerId, loanId)),
  });
  await expect(page.getByText("borrowers.csv")).toBeVisible();
  await expect(page.getByText("1 row", { exact: true })).toBeVisible();
  await expect(page.getByText("No errors")).toBeVisible();
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page).toHaveURL(/\/campaigns\/[0-9a-f]+$/);
  await expect(page.getByRole("heading", { name })).toBeVisible();
}

async function openSoftphoneAs(context: BrowserContext, customerName: RegExp): Promise<Page> {
  const softphone = await context.newPage();
  await softphone.goto("/softphone");
  await softphone.getByRole("combobox", { name: "This is the phone of" }).click();
  await softphone.getByRole("option", { name: customerName }).click();
  await expect(softphone.getByText("Waiting for calls")).toBeVisible();
  await expect(softphone.getByText("Connecting to the phone line…")).toBeHidden();
  return softphone;
}

async function expectAtLeastTouchSize(button: Locator) {
  const box = await button.boundingBox();
  expect(box?.width).toBeGreaterThanOrEqual(MIN_TOUCH_TARGET_PX);
  expect(box?.height).toBeGreaterThanOrEqual(MIN_TOUCH_TARGET_PX);
}

async function say(softphone: Page, text: string) {
  await softphone.getByLabel(/Say as the customer/).fill(text);
  await softphone.getByRole("button", { name: "Send" }).click();
}

async function sayAndWaitForReply(softphone: Page, text: string) {
  const agentLines = softphone.getByRole("log", { name: "Call transcript" }).getByText("CallPilot AI", { exact: true });
  const linesBefore = await agentLines.count();
  await say(softphone, text);
  await expect.poll(() => agentLines.count()).toBeGreaterThan(linesBefore);
}

async function answerAndVerifyAsAarav(softphone: Page) {
  await softphone.getByRole("button", { name: "Answer" }).click();
  await expect(softphone.getByText(/this is CallPilot, an AI assistant calling from Nova Bank/)).toBeVisible();
  await sayAndWaitForReply(softphone, "yes");
  await sayAndWaitForReply(softphone, "yes it's me");
  const textsBefore = await passcodeTexts(softphone).count();
  await sayAndWaitForReply(softphone, AARAV_SPOKEN_DETAILS);
  await expect(softphone.getByText("T1 Basic")).toBeVisible();

  const keypad = softphone.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(softphone, textsBefore);
  await keypad.focus();
  await softphone.keyboard.type(passcode);
  await softphone.keyboard.press("Enter");
  await expect(softphone.getByText("T2 Verified")).toBeVisible();
}

// A borrower with no final state (no promise, opt-out or wrong number) can be called again, so the run ends as Ready.
async function expectRunEndedWithBorrowerStillOpen(page: Page) {
  await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
}

async function expectProgress(page: Page, text: string) {
  await expect(page.getByText(text, { exact: true })).toBeVisible();
  await expect(page.getByRole("progressbar")).toHaveAttribute("aria-valuetext", text);
}

async function expectOutcomeCount(page: Page, label: string, count: number) {
  const badge = page.getByRole("list", { name: "Call outcomes" }).getByRole("listitem").filter({ hasText: label });
  await expect(badge).toHaveText(`${label}${count}`);
}

test.describe("reminder campaign", () => {
  test("a borrower promises to pay on the softphone and the campaign row updates without a reload", async ({
    page,
    context,
  }) => {
    await signIn(page);

    await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Campaigns" }).click();
    await expect(page).toHaveURL(/\/campaigns$/);
    await expect(page.getByRole("heading", { name: "No campaigns yet" })).toBeVisible();
    await page.getByRole("link", { name: "New campaign" }).click();
    await expect(page).toHaveURL(/\/campaigns\/new$/);

    await createCampaignFor(page, "December reminders", "cust-aarav", "loan-cust-aarav");
    await expect(page.getByText("Not called yet")).toBeVisible();
    await expectProgress(page, "0 / 1 borrowers");
    await expectOutcomeCount(page, "Promise to pay", 0);

    const softphone = await openSoftphoneAs(context, /Aarav Mehta/);
    await page.getByRole("button", { name: "Start run" }).click();

    await expect(softphone.getByRole("heading", { name: "Nova Bank", exact: true })).toBeVisible();
    await expect(softphone.getByText("Incoming call")).toBeVisible();
    await expect(softphone.locator(".live-ring")).not.toHaveCSS("animation-name", "none");
    await expectAtLeastTouchSize(softphone.getByRole("button", { name: "Answer" }));
    await expectAtLeastTouchSize(softphone.getByRole("button", { name: "Decline" }));

    await answerAndVerifyAsAarav(softphone);
    await expect(softphone.getByText("Our records show an overdue amount of ₹36,900")).toBeVisible();

    const promisedFor = istDate(PROMISE_IN_DAYS);
    await sayAndWaitForReply(softphone, `${PROMISE_AMOUNT_RUPEES} by ${promisedFor.iso}`);
    await sayAndWaitForReply(softphone, "yes");
    await expect(softphone.getByText("Call ended")).toBeVisible({ timeout: 20_000 });

    const promiseText = new RegExp(`Promise to pay ₹5,000 · ${promisedFor.day} \\w+ ${promisedFor.year}`);
    await expect(page.getByRole("row", { name: /Aarav Mehta/ }).getByText(promiseText)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("status").filter({ hasText: "Aarav Mehta: Promise to pay" })).toHaveCount(1);
    await expect(page.getByText("Finished", { exact: true })).toBeVisible();
    await expectProgress(page, "1 / 1 borrowers");
    await expect(page.getByText("Calls made: 1")).toBeVisible();
    await expectOutcomeCount(page, "Promise to pay", 1);
    await expectOutcomeCount(page, "No answer", 0);
    await expect(page.getByRole("link", { name: /View call.*Aarav Mehta/ })).toHaveAttribute("href", /\/calls\/[0-9a-f]+$/);
  });

  test("a borrower who declines the ring is recorded as no answer", async ({ page, context }) => {
    await signIn(page);
    await createCampaignFor(page, "Decline reminders", "cust-diya", "loan-cust-diya");
    const softphone = await openSoftphoneAs(context, /Diya Kapoor/);

    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page.getByText("Running", { exact: true })).toBeVisible();
    await expect(softphone.getByRole("heading", { name: "Nova Bank", exact: true })).toBeVisible();
    await softphone.getByRole("button", { name: "Decline" }).click();

    await expect(softphone.getByText("Waiting for calls")).toBeVisible();
    await expect(page.getByRole("row", { name: /Diya Kapoor/ }).getByText("No answer", { exact: true })).toBeVisible({
      timeout: 15_000,
    });
    await expectOutcomeCount(page, "No answer", 1);
    await expectRunEndedWithBorrowerStillOpen(page);
  });

  test("with reduced motion the ring stands still and still says Incoming call", async ({ page, context }) => {
    await signIn(page);
    await createCampaignFor(page, "Reduced motion reminders", "cust-karan", "loan-cust-karan");
    const softphone = await openSoftphoneAs(context, /Karan Malhotra/);
    await softphone.emulateMedia({ reducedMotion: "reduce" });

    await page.getByRole("button", { name: "Start run" }).click();
    await expect(page.getByText("Running", { exact: true })).toBeVisible();

    await expect(softphone.getByText("Incoming call")).toBeVisible();
    await expect(softphone.locator(".live-ring")).toHaveCSS("animation-name", "none");
    await softphone.getByRole("button", { name: "Decline" }).click();
    await expectRunEndedWithBorrowerStillOpen(page);
  });
});
