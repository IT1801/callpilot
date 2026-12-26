import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { startRingingRun } from "./support/campaign-run";
import { sayAsCustomer } from "./support/softphone-say";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

// Each borrower is rung by one test only, because contact rules allow one attempt a day per borrower across campaigns.
const CAMPAIGN_NAME = "Failed check reminders";
const IST_OFFSET_MS = 330 * 60 * 1000;
const MS_PER_DAY = 24 * 60 * 60 * 1000;
const OVERDUE_SINCE_DAYS_AGO = 30;
const WRONG_DETAILS = "my date of birth is 1 January 1990 and the last four digits are 0000";

function istIsoDate(daysFromToday: number): string {
  return new Date(Date.now() + IST_OFFSET_MS + daysFromToday * MS_PER_DAY).toISOString().slice(0, 10);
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
    buffer: Buffer.from(
      `customer_id,loan_id,overdue_amount,overdue_since,timezone\n${customerId},${loanId},36900.00,${istIsoDate(-OVERDUE_SINCE_DAYS_AGO)},\n`,
    ),
  });
  await expect(page.getByText("No errors")).toBeVisible();
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page).toHaveURL(/\/campaigns\/[0-9a-f]+$/);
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

test("an outbound call that fails verification reaches the escalation inbox with the campaign, the overdue amount and a not-verified warning", async ({
  page,
  context,
}) => {
  await signIn(page);
  await createCampaignFor(page, CAMPAIGN_NAME, "cust-karan", "loan-cust-karan");
  const campaignUrl = page.url();
  const softphone = await openSoftphoneAs(context, /Karan Malhotra/);
  await softphone.emulateMedia({ reducedMotion: "reduce" });

  await startRingingRun(page);
  await expect(softphone.getByText("Incoming call")).toBeVisible();
  await expect(softphone.locator(".live-ring")).toHaveCSS("animation-name", "none");
  await softphone.getByRole("button", { name: "Answer" }).click();
  await sayAsCustomer(softphone, "yes");
  await sayAsCustomer(softphone, "yes it's me");
  await sayAsCustomer(softphone, WRONG_DETAILS);

  await expect(softphone.getByText("I'm sorry, I couldn't verify you. I'll connect you to a person now.")).toBeVisible();

  await page.goto("/escalations");
  // Other specs also escalate Karan, so pick the card that is still waiting and says the caller could not be verified.
  const card = page
    .getByRole("button", { name: /Karan Malhotra/ })
    .filter({ hasText: "Waiting" })
    .filter({ hasText: "The caller could not be verified." });
  await expect(card).toBeVisible();
  await card.click();
  const packet = page.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByRole("heading", { name: "Outbound reminder" })).toBeVisible();
  await expect(packet.getByText(CAMPAIGN_NAME)).toBeVisible();
  await expect(packet.getByText("₹36,900")).toBeVisible();
  await expect(packet.getByText("Not verified: don't discuss the loan")).toBeVisible();

  await page.goto("/calls");
  const outboundRow = page.getByRole("row", { name: /Karan Malhotra/ }).filter({ hasText: `Outbound reminder · ${CAMPAIGN_NAME}` });
  await expect(outboundRow).toHaveCount(1);

  await softphone.getByRole("button", { name: "Hang up" }).click();
  await page.goto(campaignUrl);
  const row = page.getByRole("row", { name: /Karan Malhotra/ });
  await expect(row.getByText("Connected", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(row.getByText("Verification failed")).toBeVisible();
});

test("a wrong number is recorded as Connected with Wrong number, and the borrower is not dialled again", async ({
  page,
  context,
}) => {
  const neha = /Neha Joshi/;
  await signIn(page);
  await createCampaignFor(page, "Wrong number reminders", "cust-neha", "loan-cust-neha");
  const softphone = await openSoftphoneAs(context, neha);

  await startRingingRun(page);
  await expect(softphone.getByText("Incoming call")).toBeVisible();
  await softphone.getByRole("button", { name: "Answer" }).click();
  await sayAsCustomer(softphone, "yes");
  await sayAsCustomer(softphone, "sorry, wrong number");

  await expect(softphone.getByText("Call ended")).toBeVisible({ timeout: 20_000 });
  const row = page.getByRole("row", { name: neha });
  await expect(row.getByText("Connected", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(row.getByText("Wrong number", { exact: true })).toBeVisible();
  await expect(page.getByText("Finished", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Start run" })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("button", { name: "Start run" })).toHaveCount(0);
  await expect(softphone.getByText("Incoming call")).toBeHidden();
  await expect(row.getByRole("cell").nth(3)).toHaveText("1");
});
