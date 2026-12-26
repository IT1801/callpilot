import { expect, test, type Page } from "@playwright/test";
import { startRingingRun } from "./support/campaign-run";
import { sayAsCustomer } from "./support/softphone-say";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

// Arjun can be rung once a day, so this one call walks through every promise rule.
const ARJUN_SPOKEN_DETAILS = "my date of birth is 3 November 1986 and the last four digits are 8035";
const OVERDUE_RUPEES = "₹36,900";
const IST_OFFSET_MS = 330 * 60 * 1000;
const MS_PER_DAY = 24 * 60 * 60 * 1000;
const OVERDUE_SINCE_DAYS_AGO = 30;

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

async function createCampaignForArjun(page: Page, name: string) {
  await page.goto("/campaigns/new");
  await page.getByLabel("Campaign name").fill(name);
  await page.getByLabel("Borrower CSV file").setInputFiles({
    name: "borrowers.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `customer_id,loan_id,overdue_amount,overdue_since,timezone\ncust-arjun,loan-cust-arjun,36900.00,${istIsoDate(-OVERDUE_SINCE_DAYS_AGO)},\n`,
    ),
  });
  await expect(page.getByText("No errors")).toBeVisible();
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page).toHaveURL(/\/campaigns\/[0-9a-f]+$/);
}

async function verifyAsArjun(softphone: Page) {
  await softphone.getByRole("button", { name: "Answer" }).click();
  await sayAsCustomer(softphone, "yes");
  await sayAsCustomer(softphone, "yes it's me");
  const textsBefore = await passcodeTexts(softphone).count();
  await sayAsCustomer(softphone, ARJUN_SPOKEN_DETAILS);
  const keypad = softphone.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(softphone, textsBefore);
  await keypad.focus();
  await softphone.keyboard.type(passcode);
  await softphone.keyboard.press("Enter");
  await expect(softphone.getByText("T2 Verified")).toBeVisible();
  await expect(softphone.getByText(`Our records show an overdue amount of ${OVERDUE_RUPEES}`)).toBeVisible();
}

test("a borrower asked for too much hears the overdue amount, can say no at the read-back, and ends with a partial promise", async ({
  page,
  context,
}) => {
  await signIn(page);
  await createCampaignForArjun(page, "Promise rules reminders");
  const softphone = await context.newPage();
  await softphone.goto("/softphone");
  await softphone.getByRole("combobox", { name: "This is the phone of" }).click();
  await softphone.getByRole("option", { name: /Arjun Rao/ }).click();
  await expect(softphone.getByText("Waiting for calls")).toBeVisible();
  await expect(softphone.getByText("Connecting to the phone line…")).toBeHidden();

  await startRingingRun(page);
  await expect(softphone.getByText("Incoming call")).toBeVisible();
  await verifyAsArjun(softphone);

  const transcript = softphone.getByRole("log", { name: "Call transcript" });
  const rowOfArjun = page.getByRole("row", { name: /Arjun Rao/ });

  await sayAsCustomer(softphone, "99999 next friday");
  await expect(
    transcript.getByText(`The overdue amount is ${OVERDUE_RUPEES}, so I can't take a promise for more than that. How much will you pay?`),
  ).toBeVisible();
  await expect(rowOfArjun.getByText(/Promise to pay/)).toHaveCount(0);

  await sayAsCustomer(softphone, "5000 next friday");
  await expect(transcript.getByText(/Just to confirm: you will pay ₹5,000 on .* Is that right\?/)).toHaveCount(1);
  await sayAsCustomer(softphone, "no");
  await expect(transcript.getByText("No problem. How much will you pay, and on what date?")).toBeVisible();
  await expect(rowOfArjun.getByText(/Promise to pay/)).toHaveCount(0);

  await sayAsCustomer(softphone, "5000 next friday");
  await expect(transcript.getByText(/Just to confirm: you will pay ₹5,000 on .* Is that right\?/)).toHaveCount(2);
  await sayAsCustomer(softphone, "yes");
  await expect(transcript.getByText(/Thank you\. I've noted that you will pay ₹5,000 on /)).toBeVisible();
  await expect(softphone.getByText("Call ended")).toBeVisible({ timeout: 20_000 });

  const row = rowOfArjun;
  await expect(row.getByText(/Promise to pay ₹5,000 · \d+ \w+ \d{4}/)).toBeVisible({ timeout: 15_000 });
  await expect(row.getByText("Partial", { exact: true })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: /Arjun Rao: Promise to pay ₹5,000 .* · Partial/ })).toHaveCount(1);
});
