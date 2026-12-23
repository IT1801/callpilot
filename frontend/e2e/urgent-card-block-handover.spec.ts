import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";
import { passcodeTexts, readNewPasscodeFromOutbox } from "./support/passcode-outbox";

const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const AFTER_AGREEMENT = "Thank you. How can I help you today?";
const CONNECTING_TO_PERSON = "I'll connect you to a person now.";
const KARAN = "Karan Malhotra";
const KARAN_DATE_OF_BIRTH = "1979-07-18";
const KARAN_WRONG_DATE_OF_BIRTH = "1979-07-19";
const KARAN_ACCOUNT_LAST_FOUR = "5507";

// This spec runs after the takeover specs and before the verified card-block spec; Karan is the one customer neither of
// the later ones needs. A supervisor's open dashboard counts as "free", so every context opened here is closed after.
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
  await page.getByRole("link", { name: "Escalations" }).click();
  await expect(page.getByRole("heading", { name: "Escalations", level: 1 })).toBeVisible();
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeHidden();
  return page;
}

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

async function startCardBlockCallAsKaran(page: Page) {
  await page.goto("/demo-call");
  await page.getByRole("combobox", { name: "Calling as" }).click();
  await page.getByRole("option", { name: new RegExp(KARAN) }).click();
  await page.getByRole("button", { name: "Start call" }).click();
  await expect(page.getByText(CONSENT_WORDING_START)).toBeVisible();
  await say(page, "yes");
  await expect(page.getByText(AFTER_AGREEMENT)).toBeVisible();
  await sayAndWaitForReply(page, "I lost my debit card");
}

function differentCode(code: string): string {
  return code
    .split("")
    .map((digit) => String((Number(digit) + 1) % 10))
    .join("");
}

// Earlier tests leave their escalations behind as "Callback needed", so the caller on the line now is the one still waiting.
const waitingUrgentKaranCard = (supervisor: Page) =>
  supervisor
    .getByRole("button", { name: new RegExp(KARAN) })
    .filter({ hasText: "Urgent" })
    .filter({ hasNotText: "Callback needed" });

test("a wrong keypad code on a card-block call puts an urgent escalation at the top of the supervisor's inbox", async ({
  browser,
  page,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  await startCardBlockCallAsKaran(page);
  const textsBefore = await passcodeTexts(page).count();
  await sayAndWaitForReply(page, `my date of birth is ${KARAN_DATE_OF_BIRTH} and my account ends ${KARAN_ACCOUNT_LAST_FOUR}`);
  const keypad = page.getByRole("group", { name: "Passcode keypad" });
  await expect(keypad).toBeVisible();
  const passcode = await readNewPasscodeFromOutbox(page, textsBefore);

  await keypad.focus();
  await page.keyboard.type(differentCode(passcode));
  await page.keyboard.press("Enter");
  await expect(page.getByText(CONNECTING_TO_PERSON)).toBeVisible();

  const card = waitingUrgentKaranCard(supervisor);
  await expect(card).toBeVisible();
  await expect(card).toHaveText(/Urgent/);
  await expect(supervisor.getByRole("main").getByRole("listitem").first().getByRole("button")).toContainText("Urgent");
  await expect(supervisor.getByText("New urgent escalation from Karan Malhotra")).toBeAttached();

  await card.click();
  const packet = supervisor.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByText("Urgent")).toBeVisible();
  const cardBlock = packet.getByRole("heading", { name: "Card block" }).locator("..");
  await expect(cardBlock).toContainText("Lost");
  await expect(cardBlock).toContainText("Card not blocked");
  const timeline = packet.getByRole("heading", { name: "Verification timeline" }).locator("..");
  await expect(timeline.getByRole("listitem")).toHaveCount(3);
  const passcodeEntries = timeline.getByRole("listitem").filter({ hasText: "One-time passcode" });
  await expect(passcodeEntries).toHaveCount(2);
  await expect(passcodeEntries.first()).toContainText("Sent");
  await expect(passcodeEntries.last()).toContainText("Wrong code");
  await expect(packet.getByText(passcode)).toHaveCount(0);
});

test("a wrong date of birth on a card-block call also becomes an urgent escalation showing Card not blocked", async ({
  browser,
  page,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  await startCardBlockCallAsKaran(page);

  await sayAndWaitForReply(page, `my date of birth is ${KARAN_WRONG_DATE_OF_BIRTH} and my account ends ${KARAN_ACCOUNT_LAST_FOUR}`);
  await expect(page.getByText(CONNECTING_TO_PERSON)).toBeVisible();
  await expect(page.getByRole("group", { name: "Passcode keypad" })).toBeHidden();

  const card = waitingUrgentKaranCard(supervisor);
  await expect(card).toBeVisible();
  await card.click();
  const packet = supervisor.getByRole("region", { name: "Handover summary" });
  await expect(packet.getByText("Urgent")).toBeVisible();
  const cardBlock = packet.getByRole("heading", { name: "Card block" }).locator("..");
  await expect(cardBlock).toContainText("Lost");
  await expect(cardBlock).toContainText("Card not blocked");
  await expect(packet.getByText("One-time passcode")).toHaveCount(0);
});
