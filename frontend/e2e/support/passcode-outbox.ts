import { expect, type Page } from "@playwright/test";

// The outbox lists a customer's texts newest first and keeps every earlier call's code, so the new code is the first
// one, and only once the list has grown past what it held before this call asked for one.
export const passcodeTexts = (page: Page) =>
  page.getByRole("region", { name: "Text messages" }).getByText(/\b\d{6}\b/);

export async function readNewPasscodeFromOutbox(page: Page, textsBefore: number): Promise<string> {
  await expect(passcodeTexts(page)).toHaveCount(textsBefore + 1, { timeout: 15_000 });
  const match = (await passcodeTexts(page).first().textContent())?.match(/\b(\d{6})\b/);
  if (!match) throw new Error("No 6-digit code in the outbox");
  return match[1];
}
