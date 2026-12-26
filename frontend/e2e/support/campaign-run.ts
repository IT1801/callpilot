import { expect, type Page } from "@playwright/test";

const RUN_REQUEST_TIMEOUT_MS = 30_000;

// A run left over from an earlier spec can still be winding down, and the server refuses a second one meanwhile.
// So the press is repeated until the server accepts it, and only then does the test go on to wait for the ring.
export async function startRun(page: Page, { expectRunning }: { expectRunning: boolean }) {
  await expect(async () => {
    const [response] = await Promise.all([
      page.waitForResponse((reply) => reply.request().method() === "POST" && /\/campaigns\/[^/]+\/run$/.test(reply.url())),
      page.getByRole("button", { name: "Start run" }).click(),
    ]);
    expect(response.ok(), "the server accepts the run").toBe(true);
  }).toPass({ timeout: RUN_REQUEST_TIMEOUT_MS });
  if (expectRunning) await expect(page.getByText("Running", { exact: true })).toBeVisible();
}

export const startRingingRun = (page: Page) => startRun(page, { expectRunning: true });
export const startRunWithNoRing = (page: Page) => startRun(page, { expectRunning: false });
