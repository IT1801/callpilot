import { expect, test, type Browser, type BrowserContext, type Locator, type Page } from "@playwright/test";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

const SECOND_SUPERVISOR_EMAIL = "meera.iyer@novabank.example";
const CONSENT_WORDING_START = "Welcome to Nova Bank. I'm CallPilot, an AI assistant.";
const CONNECTING_TO_PERSON = "I'll connect you to a person now.";
const STILL_CONNECTING = "Thank you for waiting. I'm still connecting you to a person.";
const UNDO_WINDOW_MS = 8_000;

// A supervisor's open dashboard counts as "free" and an open demo call keeps its escalation alive,
// so every browser context opened here is closed after its test.
const openContexts: BrowserContext[] = [];

test.afterEach(async () => {
  await Promise.all(openContexts.splice(0).map((context) => context.close()));
});

async function newPage(browser: Browser): Promise<Page> {
  const context = await browser.newContext();
  openContexts.push(context);
  return context.newPage();
}

async function signInAsSupervisor(browser: Browser, email = SUPERVISOR_EMAIL): Promise<Page> {
  const page = await newPage(browser);
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
  await page.getByRole("link", { name: "Escalations" }).click();
  await expect(page.getByRole("heading", { name: "Escalations", level: 1 })).toBeVisible();
  await expect(page.getByText("Live updates paused. Reconnecting…")).toBeHidden();
  return page;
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

async function refuseRecording(page: Page, customerName: string) {
  await startDemoCallAs(page, customerName);
  await say(page, "no");
  await expect(page.getByText(CONNECTING_TO_PERSON)).toBeVisible();
}

// Earlier specs leave "Callback needed" cards behind for the same customers, so only a card still waiting counts.
function waitingCard(supervisor: Page, customerName: string): Locator {
  return supervisor
    .getByRole("button", { name: new RegExp(customerName) })
    .filter({ hasNotText: "Callback needed" });
}

function acceptButton(supervisor: Page): Locator {
  return supervisor.getByRole("button", { name: "Accept and take over" });
}

function liveTakeover(supervisor: Page): Locator {
  return supervisor.getByRole("region", { name: "Live takeover" });
}

function announcement(supervisor: Page, text: string): Locator {
  return supervisor.getByRole("status").filter({ hasText: text });
}

async function selectWaitingEscalation(supervisor: Page, customerName: string) {
  await waitingCard(supervisor, customerName).click();
  await expect(supervisor.getByRole("region", { name: "Handover summary" }).getByRole("heading", { name: customerName })).toBeVisible();
}

async function takeOver(supervisor: Page, customerName: string) {
  await selectWaitingEscalation(supervisor, customerName);
  await acceptButton(supervisor).click();
  await expect(liveTakeover(supervisor).getByRole("heading", { name: `Live call with ${customerName}` })).toBeVisible();
}

function callerAiLines(page: Page): Locator {
  return page.getByText("CallPilot AI", { exact: true });
}

test("a supervisor takes over with the A key, talks with the caller as Supervisor, and ends the call", async ({
  browser,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Diya Kapoor");
  await selectWaitingEscalation(supervisor, "Diya Kapoor");
  const aiLinesBeforeTakeover = await callerAiLines(caller).count();

  await supervisor.keyboard.press("a");

  const takeover = liveTakeover(supervisor);
  await expect(takeover.getByRole("heading", { name: "Live call with Diya Kapoor" })).toBeFocused();
  await expect(announcement(supervisor, "Takeover started with Diya Kapoor. You are now connected to the caller.")).toHaveAttribute(
    "aria-live",
    "polite",
  );
  await expect(waitingCard(supervisor, "Diya Kapoor")).toHaveCount(0);
  await expect(takeover.getByText("Test mode: no microphone")).toBeVisible();

  await supervisor.getByLabel(/Say as the supervisor/).fill("Hello, this is Priya from Nova Bank.");
  await supervisor.getByRole("button", { name: "Send" }).click();

  await expect(caller.getByText("Hello, this is Priya from Nova Bank.")).toBeVisible();
  await expect(caller.getByText("Supervisor", { exact: true })).toBeVisible();
  await expect(takeover.getByText("Hello, this is Priya from Nova Bank.")).toBeVisible();

  await say(caller, "I have lost my card");
  await expect(takeover.getByText("I have lost my card")).toBeVisible();
  await expect(callerAiLines(caller)).toHaveCount(aiLinesBeforeTakeover);

  await takeover.getByRole("button", { name: "End call" }).click();

  await expect(takeover.getByRole("heading", { name: "Call ended with Diya Kapoor" })).toBeVisible();
  await expect(takeover.getByText("Completed", { exact: true })).toBeVisible();
  await expect(takeover.getByText("The call is complete and the escalation is resolved.")).toBeVisible();
  await expect(announcement(supervisor, "Call ended. The escalation is resolved.")).toBeAttached();
  await expect(caller.getByRole("status").filter({ hasText: "Call ended" })).toBeVisible();

  await takeover.getByRole("button", { name: "Back to escalations" }).click();
  await expect(waitingCard(supervisor, "Diya Kapoor")).toHaveCount(0);
});

test("the undo toast counts down for eight seconds and then goes away", async ({ browser }) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Aarav Mehta");

  await takeOver(supervisor, "Aarav Mehta");

  const toast = supervisor.getByRole("group", { name: "Takeover confirmation" });
  await expect(toast).toContainText("You took over the call with Aarav Mehta.");
  await expect(toast).toContainText(/Undo available for [4-8]s\./);
  await expect(toast).toBeHidden({ timeout: UNDO_WINDOW_MS + 2_000 });
  await expect(liveTakeover(supervisor).getByRole("button", { name: "End call" })).toBeEnabled();
});

test("Undo disconnects the supervisor, plays the hold line to the caller and puts the escalation back in the inbox", async ({
  browser,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Karan Malhotra");
  await takeOver(supervisor, "Karan Malhotra");

  await supervisor.getByRole("group", { name: "Takeover confirmation" }).getByRole("button", { name: "Undo" }).click();

  await expect(liveTakeover(supervisor)).toHaveCount(0);
  await expect(announcement(supervisor, "Takeover undone. The escalation is back in the inbox.")).toBeAttached();
  await expect(waitingCard(supervisor, "Karan Malhotra")).toContainText("Waiting");
  await expect(caller.getByText(STILL_CONNECTING)).toBeVisible();

  await waitingCard(supervisor, "Karan Malhotra").click();
  await expect(acceptButton(supervisor)).toBeEnabled();
});

test("after Undo the escalation can be taken over again", async ({ browser }) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Ishita Banerjee");
  await takeOver(supervisor, "Ishita Banerjee");
  await supervisor.getByRole("button", { name: "Undo" }).click();
  await expect(caller.getByText(STILL_CONNECTING)).toBeVisible();

  await takeOver(supervisor, "Ishita Banerjee");

  await supervisor.getByLabel(/Say as the supervisor/).fill("Sorry for the wait.");
  await supervisor.getByRole("button", { name: "Send" }).click();
  await expect(caller.getByText("Sorry for the wait.")).toBeVisible();
});

test("when the caller hangs up during a takeover the supervisor sees Caller disconnected and the call ends", async ({
  browser,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Rohan Deshmukh");
  await takeOver(supervisor, "Rohan Deshmukh");

  await caller.getByRole("button", { name: "Hang up" }).click();

  const takeover = liveTakeover(supervisor);
  await expect(takeover.getByText("Caller disconnected")).toBeVisible();
  await expect(takeover.getByRole("heading", { name: "Call ended with Rohan Deshmukh" })).toBeFocused();
  await expect(announcement(supervisor, "Caller disconnected. The call has ended.")).toBeAttached();
  await expect(takeover.getByRole("button", { name: "End call" })).toHaveCount(0);
});

test("when microphone access is denied the takeover does not start, an error says why, and the escalation stays in the inbox", async ({
  browser,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  await supervisor.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("Permission denied", "NotAllowedError"));
  });
  await supervisor.route("**/api/demo/config", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), fakeProviders: false } });
  });
  const caller = await newPage(browser);
  await askForAPerson(caller, "Diya Kapoor");
  await selectWaitingEscalation(supervisor, "Diya Kapoor");

  await acceptButton(supervisor).click();

  const error = supervisor.getByRole("alert").filter({ hasText: "Microphone access was blocked" });
  await expect(error).toContainText("so the takeover didn't start.");
  await expect(error).toContainText("The escalation is still in the inbox.");
  await expect(liveTakeover(supervisor)).toHaveCount(0);
  await expect(waitingCard(supervisor, "Diya Kapoor")).toContainText("Waiting");
  await expect(acceptButton(supervisor)).toBeEnabled();
  await expect(caller.getByText("Supervisor", { exact: true })).toHaveCount(0);
});

test("a second supervisor sees who already has the call and cannot take it", async ({ browser }) => {
  const first = await signInAsSupervisor(browser, SUPERVISOR_EMAIL);
  const second = await signInAsSupervisor(browser, SECOND_SUPERVISOR_EMAIL);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Aarav Mehta");
  await selectWaitingEscalation(second, "Aarav Mehta");
  await expect(acceptButton(second)).toBeEnabled();

  await takeOver(first, "Aarav Mehta");

  await expect(second.getByText("Already taken over by Priya Nair")).toBeVisible();
  await expect(acceptButton(second)).toBeDisabled();
  await expect(waitingCard(second, "Aarav Mehta")).toHaveCount(0);
  await expect(second.getByRole("group", { name: "Takeover confirmation" })).toHaveCount(0);
});

test("a supervisor already in a takeover cannot accept another escalation and sees why", async ({ browser }) => {
  const supervisor = await signInAsSupervisor(browser);
  const firstCaller = await newPage(browser);
  const secondCaller = await newPage(browser);
  await askForAPerson(firstCaller, "Karan Malhotra");
  await askForAPerson(secondCaller, "Ishita Banerjee");
  await expect(waitingCard(supervisor, "Ishita Banerjee")).toBeVisible();
  await takeOver(supervisor, "Karan Malhotra");

  await waitingCard(supervisor, "Ishita Banerjee").click();

  await expect(acceptButton(supervisor)).toBeDisabled();
  await expect(
    supervisor.getByText("You're already in a takeover. End that call before accepting another."),
  ).toBeVisible();
  await expect(supervisor.getByText("You're on a live call with Karan Malhotra.")).toBeVisible();
  await supervisor.keyboard.press("a");
  await expect(waitingCard(supervisor, "Ishita Banerjee")).toContainText("Waiting");

  await supervisor.getByRole("button", { name: "Go to live call" }).click();
  await liveTakeover(supervisor).getByRole("button", { name: "End call" }).click();
  await expect(liveTakeover(supervisor).getByRole("heading", { name: "Call ended with Karan Malhotra" })).toBeVisible();
  await liveTakeover(supervisor).getByRole("button", { name: "Back to escalations" }).click();

  await waitingCard(supervisor, "Ishita Banerjee").click();
  await expect(acceptButton(supervisor)).toBeEnabled();
});

test("after a consent refusal the supervisor is reminded the call is recorded and their part is transcribed", async ({
  browser,
}) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await refuseRecording(caller, "Rohan Deshmukh");
  await expect(waitingCard(supervisor, "Rohan Deshmukh")).toContainText("Waiting");

  await takeOver(supervisor, "Rohan Deshmukh");

  const takeover = liveTakeover(supervisor);
  await expect(takeover.getByText("This call is recorded. Tell the caller.")).toBeVisible();
  await supervisor.getByLabel(/Say as the supervisor/).fill("This part of the call is recorded.");
  await supervisor.getByRole("button", { name: "Send" }).click();
  await expect(caller.getByText("This part of the call is recorded.")).toBeVisible();
  await expect(takeover.getByText("This part of the call is recorded.")).toBeVisible();
});

test("a call that agreed to recording shows no recording reminder", async ({ browser }) => {
  const supervisor = await signInAsSupervisor(browser);
  const caller = await newPage(browser);
  await askForAPerson(caller, "Diya Kapoor");

  await takeOver(supervisor, "Diya Kapoor");

  await expect(liveTakeover(supervisor).getByText("This call is recorded. Tell the caller.")).toHaveCount(0);
});
