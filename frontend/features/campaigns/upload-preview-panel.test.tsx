import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { UploadPreview } from "@/lib/api-schemas";
import userEvent from "@testing-library/user-event";
import { UploadErrorList, UploadPreviewPanel, type PreviewState } from "./upload-preview-panel";

const cleanPreview: UploadPreview = { fileName: "borrowers.csv", rowCount: 2, errors: [] };
const ready = (preview: UploadPreview): PreviewState => ({ kind: "ready", preview });

describe("UploadPreviewPanel", () => {
  it("announces 'No errors' politely", () => {
    render(<UploadPreviewPanel state={ready(cleanPreview)} />);

    expect(screen.getByText("No errors").closest("[aria-live]")).toHaveAttribute("aria-live", "polite");
  });

  it("is already in the page, as an empty live region, before a file is chosen", () => {
    const { container } = render(<UploadPreviewPanel state={{ kind: "empty" }} />);

    expect(container.querySelector('[aria-live="polite"]')).toBeEmptyDOMElement();
  });

  it("announces 'No errors' in the same live region that was there before the file was checked", () => {
    const { container, rerender } = render(<UploadPreviewPanel state={{ kind: "empty" }} />);
    const liveRegion = container.querySelector('[aria-live="polite"]');

    rerender(<UploadPreviewPanel state={ready(cleanPreview)} />);

    expect(container.querySelector('[aria-live="polite"]')).toBe(liveRegion);
    expect(liveRegion).toHaveTextContent("No errors");
  });

  it("does not claim 'No errors' when the file has errors", () => {
    render(
      <UploadPreviewPanel
        state={ready({ ...cleanPreview, errors: [{ row: 2, message: "Phone is missing" }] as UploadPreview["errors"] })}
      />,
    );

    expect(screen.queryByText("No errors")).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Row 2: Phone is missing");
  });

  it("writes a row error as 'Row N: message' and a file-level error as the message alone", () => {
    const errors: UploadPreview["errors"] = [
      { row: 4, message: "loan_id loan-cust-ishita is not an active loan" },
      { row: null, message: "The file has an unknown column bonus" },
    ];

    render(<UploadErrorList errors={errors} />);

    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Row 4: loan_id loan-cust-ishita is not an active loan",
      "The file has an unknown column bonus",
    ]);
  });

  it("puts the error list in the keyboard tab order", async () => {
    render(<UploadErrorList errors={[{ row: 2, message: "bad" }]} />);

    await userEvent.tab();

    expect(screen.getByRole("alert")).toHaveFocus();
  });
});
