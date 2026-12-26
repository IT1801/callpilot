import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { startRingingRun, startRunWithNoRing } from "./support/campaign-run";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

// Contact rules are per borrower across every campaign. The earlier reminder spec has already used up today's attempt
// for Diya, so the daily-limit test uses her. Vikram is for the Stop test and Karan for the right-party spec, which
// sorts after this one. The demo data has only four borrowers with an active loan, so each is rung by one test.
const IST_OFFSET_MS = 330 * 60 * 1000;
const MS_PER_DAY = 24 * 60 * 60 * 1000;
const OVERDUE_SINCE_DAYS_AGO = 30;
const NO_SOFTPHONE_RING_TIMEOUT_MS = 60_000;
const SHIFTED_CLOCK_BADGE = "Dev only: demo clock shifted";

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

const borrowerRow = (page: Page, name: RegExp) => page.getByRole("row", { name });

async function attemptsInLast7Days(page: Page, name: RegExp): Promise<string> {
  return (await borrowerRow(page, name).getByRole("cell").nth(3).innerText()).trim();
}

test.describe("reminder campaign contact rules", () => {
  test("a borrower already called today is skipped for the daily limit, with the next time they can be called", async ({
    page,
  }) => {
    const diya = /Diya Kapoor/;
    await signIn(page);
    await createCampaignFor(page, "Daily limit reminders", "cust-diya", "loan-cust-diya");
    await expect(page.getByText(SHIFTED_CLOCK_BADGE)).toBeVisible();
    await expect(page.getByText(/Dev only: demo clock shifted\s*\d+ \w+ \d{4} 12:\d\d:\d\d IST/)).toBeVisible();

    // Nobody has a softphone open, so a borrower with no attempt today is rung and gets no answer; one who was
    // already rung today is skipped straight away. Either way the borrower has used today's attempt.
    await startRunWithNoRing(page);
    await expect(borrowerRow(page, diya)).toContainText(/No answer|Skipped: daily limit reached/, {
      timeout: NO_SOFTPHONE_RING_TIMEOUT_MS,
    });
    await expect(page.getByText("Ready", { exact: true })).toBeVisible({ timeout: 15_000 });

    await startRunWithNoRing(page);

    // The daily limit lifts at midnight IST, and calling resumes when the 08:00 window opens.
    const tomorrow = istDate(1);
    await expect(borrowerRow(page, diya)).toContainText("Skipped: daily limit reached");
    await expect(borrowerRow(page, diya)).toContainText(
      new RegExp(`Next: ${tomorrow.day} \\w+ ${tomorrow.year} 08:00:00 IST`),
    );
    expect(await attemptsInLast7Days(page, diya)).toBe("1");
  });

  test("Stop run while a call is ringing records no answer and leaves the campaign stopped", async ({
    page,
    context,
  }) => {
    const vikram = /Vikram Sethi/;
    await signIn(page);
    await createCampaignFor(page, "Stop while ringing reminders", "cust-vikram", "loan-cust-vikram");
    const softphone = await openSoftphoneAs(context, vikram);

    await startRingingRun(page);
    await expect(softphone.getByText("Incoming call")).toBeVisible();
    await expect(borrowerRow(page, vikram).getByText("Calling…")).toBeVisible();
    await expect(borrowerRow(page, vikram).getByText("Not called yet")).toBeHidden();
    await page.getByRole("button", { name: "Stop run" }).click();

    await expect(borrowerRow(page, vikram).getByText("No answer", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(borrowerRow(page, vikram).getByText("Calling…")).toBeHidden();
    await expect(page.getByText("Stopped", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Start run" })).toBeEnabled();
    await expect(softphone.getByText("Waiting for calls")).toBeVisible();
    expect(await attemptsInLast7Days(page, vikram)).toBe("1");
  });
});
