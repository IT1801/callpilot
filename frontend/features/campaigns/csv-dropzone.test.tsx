import { createEvent, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CsvDropzone } from "./csv-dropzone";

const csv = (name = "borrowers.csv") => new File(["customer_id"], name, { type: "text/csv" });
const fileInput = () => screen.getByLabelText("Borrower CSV file") as HTMLInputElement;

function dropOn(target: Element, files: File[]) {
  fireEvent.drop(target, { dataTransfer: { files } });
}

describe("CsvDropzone", () => {
  it("reaches Browse with the keyboard before anything else in the dropzone", async () => {
    render(<CsvDropzone onFile={() => {}} />);

    await userEvent.tab();

    expect(screen.getByRole("button", { name: "Browse" })).toHaveFocus();
  });

  it("opens the file picker when Browse is pressed with Enter", async () => {
    render(<CsvDropzone onFile={() => {}} />);
    const openPicker = vi.spyOn(fileInput(), "click");

    await userEvent.tab();
    await userEvent.keyboard("{Enter}");

    expect(openPicker).toHaveBeenCalledTimes(1);
  });

  it("opens the file picker when Browse is pressed with Space", async () => {
    render(<CsvDropzone onFile={() => {}} />);
    const openPicker = vi.spyOn(fileInput(), "click");

    await userEvent.tab();
    await userEvent.keyboard(" ");

    expect(openPicker).toHaveBeenCalledTimes(1);
  });

  it("keeps the hidden file input out of the tab order, so Browse is the only stop", async () => {
    render(<CsvDropzone onFile={() => {}} />);

    await userEvent.tab();
    await userEvent.tab();

    expect(fileInput()).not.toHaveFocus();
  });

  it("hands over the file picked in the file picker", async () => {
    const onFile = vi.fn();
    render(<CsvDropzone onFile={onFile} />);
    const file = csv();

    await userEvent.upload(fileInput(), file);

    expect(onFile).toHaveBeenCalledWith(file);
  });

  it("lets the same file be picked again after it was chosen", async () => {
    const onFile = vi.fn();
    render(<CsvDropzone onFile={onFile} />);
    const file = csv();

    await userEvent.upload(fileInput(), file);
    await userEvent.upload(fileInput(), file);

    expect(onFile).toHaveBeenCalledTimes(2);
  });

  it("hands over a dropped file", () => {
    const onFile = vi.fn();
    render(<CsvDropzone onFile={onFile} />);
    const file = csv();

    dropOn(screen.getByText(/Drop a borrower CSV here/), [file]);

    expect(onFile).toHaveBeenCalledWith(file);
  });

  it("hands over only the first of several dropped files", () => {
    const onFile = vi.fn();
    render(<CsvDropzone onFile={onFile} />);
    const [first, second] = [csv("first.csv"), csv("second.csv")];

    dropOn(screen.getByText(/Drop a borrower CSV here/), [first, second]);

    expect(onFile).toHaveBeenCalledTimes(1);
    expect(onFile).toHaveBeenCalledWith(first);
  });

  it("does nothing when a drop carries no file", () => {
    const onFile = vi.fn();
    render(<CsvDropzone onFile={onFile} />);

    dropOn(screen.getByText(/Drop a borrower CSV here/), []);

    expect(onFile).not.toHaveBeenCalled();
  });

  it("stops the browser opening a dropped file in the tab", () => {
    render(<CsvDropzone onFile={() => {}} />);
    const target = screen.getByText(/Drop a borrower CSV here/);
    const drop = createEvent.drop(target, { dataTransfer: { files: [csv()] } });

    fireEvent(target, drop);

    expect(drop.defaultPrevented).toBe(true);
  });
});
