import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { CampaignRefusal, UploadPreview } from "@/lib/api-schemas";
import { aCampaign } from "./campaign-fixtures";
import { createCampaign, previewBorrowerFile } from "./campaign-upload-api";
import { NewCampaignForm } from "./new-campaign-form";

const push = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("./campaign-upload-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./campaign-upload-api")>()),
  previewBorrowerFile: vi.fn(),
  createCampaign: vi.fn(),
}));

const cleanPreview: UploadPreview = { fileName: "borrowers.csv", rowCount: 3, errors: [] };
const oneRowPreview: UploadPreview = { fileName: "one.csv", rowCount: 1, errors: [] };
const errorPreview: UploadPreview = {
  fileName: "borrowers-with-errors.csv",
  rowCount: 5,
  errors: [
    { row: 4, message: "loan_id loan-cust-ishita is not an active loan" },
    { row: 6, message: "overdue_amount must be a plain number above 0" },
    { row: null, message: "The file has an unknown column" },
  ],
};
const csv = (name = "borrowers.csv") => new File(["customer_id"], name, { type: "text/csv" });
const createButton = () => screen.getByRole("button", { name: "Create campaign" });
const nameInput = () => screen.getByLabelText("Campaign name");

async function chooseFile(preview: UploadPreview, file = csv(preview.fileName)) {
  vi.mocked(previewBorrowerFile).mockResolvedValue(preview);
  await userEvent.upload(screen.getByLabelText("Borrower CSV file"), file);
  await screen.findByText(preview.fileName);
  return file;
}

function refusedWith(refusal: CampaignRefusal) {
  return new ApiError(422, "Unprocessable Entity", refusal);
}

describe("NewCampaignForm", () => {
  beforeEach(() => {
    push.mockReset();
    vi.mocked(previewBorrowerFile).mockReset();
    vi.mocked(createCampaign).mockReset();
  });

  describe("before a file is chosen", () => {
    it("keeps Create campaign disabled", () => {
      render(<NewCampaignForm />);

      expect(createButton()).toBeDisabled();
    });

    it("checks nothing with the server", () => {
      render(<NewCampaignForm />);

      expect(previewBorrowerFile).not.toHaveBeenCalled();
    });
  });

  describe("the preview", () => {
    it("shows the file name and the row count", async () => {
      render(<NewCampaignForm />);

      await chooseFile(cleanPreview);

      expect(screen.getByText("borrowers.csv")).toBeInTheDocument();
      expect(screen.getByText("3 rows")).toBeInTheDocument();
    });

    it("says '1 row' for a single row", async () => {
      render(<NewCampaignForm />);

      await chooseFile(oneRowPreview);

      expect(screen.getByText("1 row")).toBeInTheDocument();
    });

    it("shows 'No errors' and enables Create campaign for a clean file", async () => {
      render(<NewCampaignForm />);

      await chooseFile(cleanPreview);

      expect(screen.getByText("No errors")).toBeInTheDocument();
      expect(createButton()).toBeEnabled();
    });

    it("lists every error with its row number and reason, and disables Create campaign", async () => {
      render(<NewCampaignForm />);

      await chooseFile(errorPreview);

      const list = screen.getByRole("alert");
      expect(within(list).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
        "Row 4: loan_id loan-cust-ishita is not an active loan",
        "Row 6: overdue_amount must be a plain number above 0",
        "The file has an unknown column",
      ]);
      expect(createButton()).toBeDisabled();
      expect(screen.queryByText("No errors")).not.toBeInTheDocument();
    });

    it("says the file is too large when the server answers 413, and keeps Create campaign disabled", async () => {
      vi.mocked(previewBorrowerFile).mockRejectedValue(new ApiError(413, "Payload Too Large"));
      render(<NewCampaignForm />);

      await userEvent.upload(screen.getByLabelText("Borrower CSV file"), csv("huge.csv"));

      expect(await screen.findByText("That file is larger than 1 MB. Upload a smaller borrower list.")).toBeInTheDocument();
      expect(createButton()).toBeDisabled();
    });

    it("disables Create campaign while the file is being checked", async () => {
      vi.mocked(previewBorrowerFile).mockReturnValue(new Promise(() => {}));
      render(<NewCampaignForm />);

      await userEvent.upload(screen.getByLabelText("Borrower CSV file"), csv());

      expect(screen.getByLabelText("Checking file")).toBeInTheDocument();
      expect(createButton()).toBeDisabled();
    });

    it("lets a file be chosen with the keyboard through Browse", async () => {
      render(<NewCampaignForm />);
      const openPicker = vi.spyOn(screen.getByLabelText("Borrower CSV file"), "click");

      screen.getByRole("button", { name: "Browse" }).focus();
      await userEvent.keyboard("{Enter}");

      expect(openPicker).toHaveBeenCalled();
    });
  });

  describe("creating", () => {
    it("sends the name and the chosen file, then opens the new campaign", async () => {
      vi.mocked(createCampaign).mockResolvedValue(aCampaign({ id: "camp-9" }));
      render(<NewCampaignForm />);
      const file = await chooseFile(cleanPreview);

      await userEvent.type(nameInput(), "December reminders");
      await userEvent.click(createButton());

      expect(createCampaign).toHaveBeenCalledWith("December reminders", file);
      expect(push).toHaveBeenCalledWith("/campaigns/camp-9");
    });

    it("disables Create campaign while the campaign is being created, so it can't be sent twice", async () => {
      vi.mocked(createCampaign).mockReturnValue(new Promise(() => {}));
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);
      await userEvent.type(nameInput(), "December reminders");

      await userEvent.click(createButton());
      await userEvent.click(createButton());

      expect(createButton()).toBeDisabled();
      expect(createCampaign).toHaveBeenCalledTimes(1);
    });

    it("shows 'Enter a campaign name' tied to the name field when the server asks for a name", async () => {
      vi.mocked(createCampaign).mockRejectedValue(refusedWith({ errors: [], nameError: "Enter a campaign name" }));
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      const message = await screen.findByText("Enter a campaign name");
      expect(nameInput()).toHaveAttribute("aria-describedby", message.id);
      expect(nameInput()).toBeInvalid();
    });

    it("does not tie the name field to a message when there is no name error", () => {
      render(<NewCampaignForm />);

      expect(nameInput()).not.toHaveAttribute("aria-describedby");
      expect(nameInput()).toBeValid();
    });

    it("clears the name error when the user tries again", async () => {
      vi.mocked(createCampaign)
        .mockRejectedValueOnce(refusedWith({ errors: [], nameError: "Enter a campaign name" }))
        .mockResolvedValueOnce(aCampaign());
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);
      await userEvent.click(createButton());
      await screen.findByText("Enter a campaign name");

      await userEvent.type(nameInput(), "December reminders");
      await userEvent.click(createButton());

      expect(screen.queryByText("Enter a campaign name")).not.toBeInTheDocument();
      expect(nameInput()).not.toHaveAttribute("aria-describedby");
    });

    it("lists the row errors the server found at create time, and lets the user try again", async () => {
      vi.mocked(createCampaign).mockRejectedValue(
        refusedWith({ errors: [{ row: 2, message: "customer_id cust-nobody is not a Nova Bank customer" }] }),
      );
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      expect(await screen.findByText("Row 2: customer_id cust-nobody is not a Nova Bank customer")).toBeInTheDocument();
      expect(createButton()).toBeEnabled();
      expect(push).not.toHaveBeenCalled();
    });

    it("says the file is larger than 1 MB when creating is refused with 413, and lets the user try again", async () => {
      vi.mocked(createCampaign).mockRejectedValue(new ApiError(413, "Payload Too Large"));
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("larger than 1 MB");
      expect(createButton()).toBeEnabled();
      expect(push).not.toHaveBeenCalled();
    });

    it("lists a file-level error from create time without a row number", async () => {
      vi.mocked(createCampaign).mockRejectedValue(
        refusedWith({ errors: [{ row: null, message: "The file has no borrower rows" }] }),
      );
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      expect(await screen.findByText("The file has no borrower rows")).toBeInTheDocument();
      expect(screen.queryByText(/Row /)).not.toBeInTheDocument();
    });

    it("shows a general message and lets the user try again when creating fails for any other reason", async () => {
      vi.mocked(createCampaign).mockRejectedValue(new ApiError(500, "Server Error"));
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      expect(await screen.findByText("Couldn't create the campaign. Try again.")).toBeInTheDocument();
      expect(createButton()).toBeEnabled();
      expect(push).not.toHaveBeenCalled();
    });

    it("shows the general message, not a blank error, when a 422 carries an unrecognised body", async () => {
      vi.mocked(createCampaign).mockRejectedValue(new ApiError(422, "Unprocessable Entity", { detail: "nope" }));
      render(<NewCampaignForm />);
      await chooseFile(cleanPreview);

      await userEvent.click(createButton());

      expect(await screen.findByText("Couldn't create the campaign. Try again.")).toBeInTheDocument();
    });
  });
});
