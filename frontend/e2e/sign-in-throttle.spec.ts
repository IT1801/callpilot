import { expect, test } from "@playwright/test";

const CREDENTIALS_MESSAGE = "Incorrect email or password.";
const THROTTLED_MESSAGE = "Too many sign-in attempts. Try again in 15 minutes.";
const FAILURES_BEFORE_THROTTLE = 5;

// The backend throttle is in memory and shared by every spec, so this one only ever fails sign-in for
// an email nobody else uses: that email gets locked out, the supervisors the other specs sign in as do not.
test("a sixth failed attempt for the same email is told to wait instead of that the password is wrong", async ({
  page,
}) => {
  const email = `throttle-e2e-${Date.now()}@novabank.example`;
  await page.goto("/sign-in");
  const alert = page.locator("p[role='alert']"); // Next's route announcer is a second role=alert on the page

  for (let attempt = 1; attempt <= FAILURES_BEFORE_THROTTLE; attempt++) {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(`wrong-password-${attempt}`);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(alert).toHaveText(CREDENTIALS_MESSAGE);
    await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  }

  await page.getByLabel("Password").fill("wrong-password-6");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(alert).toHaveText(THROTTLED_MESSAGE);
  await expect(page.getByLabel("Email")).toHaveAttribute("aria-invalid", "true");
  await expect(page).toHaveURL(/\/sign-in$/);
});
