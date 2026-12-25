import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { SUPERVISOR_EMAIL, SUPERVISOR_PASSWORD } from "../playwright.config";

// Creates no campaign, so it never disturbs the "No campaigns yet" check in the earlier reminder spec.
const SAMPLE_WITH_ERRORS = join(__dirname, "../../backend/samples/borrowers-with-errors.csv");

async function signIn(page: Page) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(SUPERVISOR_EMAIL);
  await page.getByLabel("Password").fill(SUPERVISOR_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/calls$/);
}

test("a borrower file with errors lists every error with its row number and cannot be created", async ({ page }) => {
  await signIn(page);
  await page.goto("/campaigns/new");
  await page.getByLabel("Campaign name").fill("Errors campaign");

  await page.getByLabel("Borrower CSV file").setInputFiles({
    name: "borrowers-with-errors.csv",
    mimeType: "text/csv",
    buffer: readFileSync(SAMPLE_WITH_ERRORS),
  });

  const errors = page.getByRole("alert").filter({ hasText: "Fix these before creating the campaign" });
  await expect(errors).toBeVisible();
  await expect(page.getByText("8 rows", { exact: true })).toBeVisible();
  await expect(page.getByText("No errors")).toBeHidden();
  await expect(errors.getByRole("listitem")).toHaveText([
    "Row 2: overdue_amount 36,900.00 must be a plain number above 0 with up to 2 decimals",
    "Row 3: overdue_since 05/11/2026 must be a date before today, written YYYY-MM-DD",
    "Row 4: overdue_since 2099-01-01 must be a date before today, written YYYY-MM-DD",
    "Row 5: timezone Mars/Olympus is not a valid IANA timezone name",
    "Row 6: customer_id cust-nobody is not a Nova Bank customer",
    "Row 7: loan_id loan-cust-ishita is not an active loan",
    "Row 8: loan_id loan-nobody-2 does not belong to customer cust-aarav",
    "Row 9: loan_id loan-cust-aarav repeats row 2",
  ]);
  await expect(page.getByRole("button", { name: "Create campaign" })).toBeDisabled();
});
