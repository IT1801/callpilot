import { expect, type Page } from "@playwright/test";

const SETTLE_INTERVAL_MS = 700;
const SETTLE_TIMEOUT_MS = 20_000;

// Says something as the customer, then waits until the agent has finished replying. A new agent line alone is not
// enough: it can be a late line from the previous turn, and the next utterance would then be sent mid-reply.
export async function sayAsCustomer(softphone: Page, text: string) {
  const agentLines = softphone.getByRole("log", { name: "Call transcript" }).getByText("CallPilot AI", { exact: true });
  const linesBefore = await agentLines.count();
  await softphone.getByLabel(/Say as the customer/).fill(text);
  await softphone.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => agentLines.count()).toBeGreaterThan(linesBefore);
  let previousCount = -1;
  await expect
    .poll(
      async () => {
        const count = await agentLines.count();
        const isSettled = count === previousCount;
        previousCount = count;
        return isSettled;
      },
      { intervals: [SETTLE_INTERVAL_MS], timeout: SETTLE_TIMEOUT_MS },
    )
    .toBe(true);
}
