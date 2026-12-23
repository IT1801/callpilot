import { expect, test, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";
const DIYA_DATE_OF_BIRTH = "1991-09-23";
const DIYA_ACCOUNT_LAST_FOUR = "7364";
const DIYA_CARD_LAST_FOUR = "6183";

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

async function startCallAsDiya(page: Page) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: /Diya Kapoor/ }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
  await say(page, "yes");
  await expect(page.getByText(AFTER_AGREEMENT)).toBeVisible();
}

test.use({ permissions: ["clipboard-read", "clipboard-write"] });

test("Diya blocks a lost card: verifies, enters the texted code on the keypad, confirms and sees the action card", async ({
  page,
  browser,
}) => {
  await startCallAsDiya(page);
  await expect(page.getByRole("group", { name: "Passcode keypad" })).toBeHidden();
  await expect(page.getByText("T0 Unverified")).toBeVisible();

  await sayAndWaitForReply(page, "I lost my debit card");
  const textsBefore = await passcodeTexts(page).count();
  await sayAndWaitForReply(page, `my date of birth is ${DIYA_DATE_OF_BIRTH} and my account ends ${DIYA_ACCOUNT_LAST_FOUR}`);

  const keypad = page.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  await expect(page.getByText("T1 Basic")).toBeVisible();
  await expect(page.getByText(/I'm sending a 6-digit code by text message/)).toBeVisible();
  await expect(page.getByText("0 of 6 digits entered")).toBeVisible();

  await expect(page.getByRole("region", { name: "Text messages" }).getByText("Dev only")).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(page, textsBefore);
  await expect(page.getByRole("region", { name: "Text messages" }).getByText(/\b\d{6}\b/).last()).toHaveClass(/font-mono/);
  await expect(page.getByRole("region", { name: "Text messages" }).getByText(/ IST$/).first()).toBeVisible();

  await keypad.focus();
  await page.keyboard.type(passcode.slice(0, 3));
  await expect(page.getByText("3 of 6 digits entered")).toBeVisible();
  await page.keyboard.type(passcode.slice(3));
  await expect(page.getByText("6 of 6 digits entered")).toBeVisible();
  await page.keyboard.press("Enter");

  await expect(page.getByText("DTMF sent")).toBeVisible();
  await expect(page.getByText("T2 Verified")).toBeVisible();
  await expect(keypad).toBeHidden();
  await expect(page.getByText(`I can see your debit card ending ${DIYA_CARD_LAST_FOUR}. Shall I block it?`)).toBeVisible();

  await say(page, "yes");

  const actionCard = page.getByTestId("card-blocked-action");
  await expect(actionCard).toBeVisible({ timeout: 15_000 });
  await expect(actionCard.getByText("Card blocked")).toBeVisible();
  await expect(actionCard.getByText("Blocked", { exact: true })).toBeVisible();
  await expect(actionCard.getByText(`Debit card ending ${DIYA_CARD_LAST_FOUR}`)).toBeVisible();
  const reference = (await actionCard.getByText(/^REF-[A-Z0-9]+$/).textContent()) ?? "";
  expect(reference).toMatch(/^REF-[A-Z0-9]{8}$/);
  await actionCard.getByRole("button", { name: `Copy reference ${reference}` }).click();
  await expect(actionCard.getByText("Reference copied")).toBeAttached();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(reference);
  await expect(page.getByText("DTMF sent")).toBeVisible();
  await expect(page.getByText(`Your debit card ending ${DIYA_CARD_LAST_FOUR} is now blocked.`)).toBeVisible();
  const spokenReference = (await page.getByText(/Your reference is /).textContent())?.match(/Your reference is ([^.]*)\./)?.[1];
  expect(spokenReference?.replace(/[\s,]/g, "")).toBe(reference.replace("REF-", ""));

  const passcodeOnPage = await page.getByRole("log", { name: "Call transcript" }).getByText(passcode).count();
  expect(passcodeOnPage).toBe(0);

  await page.getByRole("button", { name: "Hang up" }).click();
  await expect(page.getByText("Call ended")).toBeVisible();

  const supervisor = await browser.newContext();
  const supervisorPage = await supervisor.newPage();
  await supervisorPage.goto("/sign-in");
  await supervisorPage.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await supervisorPage.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await supervisorPage.getByRole("button", { name: "Sign in" }).click();
  await expect(supervisorPage).toHaveURL(/\/calls$/);
  await supervisorPage.getByRole("link", { name: /Diya Kapoor/ }).first().click();

  const detailCard = supervisorPage.getByTestId("card-blocked-action");
  await expect(detailCard).toBeVisible();
  await expect(detailCard.getByText(`Debit card ending ${DIYA_CARD_LAST_FOUR}`)).toBeVisible();
  await expect(detailCard.getByText(reference)).toBeVisible();
  await expect(supervisorPage.getByText("T2 Verified")).toBeVisible();
  await supervisor.close();
});
