import { expect, test, type Page } from "@playwright/test";
import { startRingingRun, startRunWithNoRing } from "./support/campaign-run";
import { sayAsCustomer } from "./support/softphone-say";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

// Sana can be rung once a day, so one call covers the whole dispute flow.
const IST_OFFSET_MS = 330 * 60 * 1000;
const MS_PER_DAY = 24 * 60 * 60 * 1000;
const OVERDUE_SINCE_DAYS_AGO = 30;
const LIFT_HOLD_CONTROL = /lift|release|remove.*hold|clear.*hold/i;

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

async function createCampaignForSana(page: Page, name: string) {
  await page.goto("/campaigns/new");
  await page.getByLabel("Campaign name").fill(name);
  await page.getByLabel("Borrower CSV file").setInputFiles({
    name: "borrowers.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `customer_id,loan_id,overdue_amount,overdue_since,timezone\ncust-sana,loan-cust-sana,36900.00,${istIsoDate(-OVERDUE_SINCE_DAYS_AGO)},\n`,
    ),
  });
  await expect(page.getByText("No errors")).toBeVisible();
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page).toHaveURL(/\/campaigns\/[0-9a-f]+$/);
}

test("a borrower who disputes the debt is opted out, a person is asked to call back, and a new campaign skips her", async ({
  page,
  context,
}) => {
  await signIn(page);
  await createCampaignForSana(page, "Dispute reminders");
  const softphone = await context.newPage();
  await softphone.goto("/softphone");
  await softphone.getByRole("combobox", { name: "This is the phone of" }).click();
  await softphone.getByRole("option", { name: /Sana Qureshi/ }).click();
  await expect(softphone.getByText("Waiting for calls")).toBeVisible();
  await expect(softphone.getByText("Connecting to the phone line…")).toBeHidden();

  await startRingingRun(page);
  await expect(softphone.getByText("Incoming call")).toBeVisible();
  await softphone.getByRole("button", { name: "Answer" }).click();
  await sayAsCustomer(softphone, "yes");
  await sayAsCustomer(softphone, "yes it's me");
  await sayAsCustomer(softphone, "I dispute this");
  const transcript = softphone.getByRole("log", { name: "Call transcript" });
  await expect(transcript.getByText("I've noted your dispute. A person will review it.")).toBeVisible();
  await expect(
    transcript.getByText("Would you like me to connect you to a person now, or would you prefer a callback?"),
  ).toBeVisible();
  await sayAsCustomer(softphone, "no thanks");
  await expect(transcript.getByText("Okay. I'll arrange for a person to call you back.")).toBeVisible();
  await expect(softphone.getByText("Call ended")).toBeVisible({ timeout: 20_000 });

  const row = page.getByRole("row", { name: /Sana Qureshi/ });
  await expect(row.getByText("Opted out", { exact: true })).toBeVisible({ timeout: 15_000 });

  await page.goto("/escalations");
  const card = page
    .getByRole("button", { name: /Sana Qureshi/ })
    .filter({ hasText: "Dispute" })
    .filter({ hasText: "Callback needed" });
  await expect(card).toHaveCount(1);
  await expect(card.getByText("Dispute", { exact: true })).toBeVisible();
  await card.click();
  const packet = page.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByText("Dispute", { exact: true })).toBeVisible();
  await expect(packet.getByText("Callback needed")).toBeVisible();
  await expect(page.getByRole("button", { name: LIFT_HOLD_CONTROL })).toHaveCount(0);
  await expect(page.getByRole("link", { name: LIFT_HOLD_CONTROL })).toHaveCount(0);

  await createCampaignForSana(page, "Dispute follow-up reminders");
  await startRunWithNoRing(page);
  const heldRow = page.getByRole("row", { name: /Sana Qureshi/ });
  await expect(heldRow.getByText("Skipped: on hold (dispute)")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: LIFT_HOLD_CONTROL })).toHaveCount(0);
  await expect(page.getByRole("link", { name: LIFT_HOLD_CONTROL })).toHaveCount(0);
});
