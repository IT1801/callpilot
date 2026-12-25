import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { UploadPreview } from "@/lib/api-schemas";
import { previewBorrowerFile } from "./campaign-upload-api";
import { useUploadPreview } from "./use-upload-preview";

vi.mock("./campaign-upload-api", () => ({ previewBorrowerFile: vi.fn() }));

const cleanPreview: UploadPreview = { fileName: "borrowers.csv", rowCount: 3, errors: [] };
const previewWithErrors: UploadPreview = {
  fileName: "borrowers.csv",
  rowCount: 4,
  errors: [{ row: 4, message: "loan_id loan-cust-ishita is not an active loan" }],
};
const csv = (name = "borrowers.csv") => new File(["customer_id"], name, { type: "text/csv" });

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

describe("useUploadPreview", () => {
  beforeEach(() => {
    vi.mocked(previewBorrowerFile).mockReset();
  });

  it("starts with no file and nothing to preview", () => {
    const { result } = renderHook(() => useUploadPreview());

    expect(result.current.file).toBeNull();
    expect(result.current.state).toEqual({ kind: "empty" });
    expect(result.current.isCleanPreview).toBe(false);
  });

  it("shows a loading state while the file is being checked", async () => {
    vi.mocked(previewBorrowerFile).mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useUploadPreview());

    act(() => void result.current.choose(csv()));

    expect(result.current.state).toEqual({ kind: "loading" });
  });

  it("keeps the chosen file and shows its preview once checked", async () => {
    vi.mocked(previewBorrowerFile).mockResolvedValue(cleanPreview);
    const file = csv();
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(file));

    expect(result.current.file).toBe(file);
    expect(result.current.state).toEqual({ kind: "ready", preview: cleanPreview });
  });

  it("counts a preview with no errors as clean", async () => {
    vi.mocked(previewBorrowerFile).mockResolvedValue(cleanPreview);
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(csv()));

    expect(result.current.isCleanPreview).toBe(true);
  });

  it("does not count a preview with errors as clean", async () => {
    vi.mocked(previewBorrowerFile).mockResolvedValue(previewWithErrors);
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(csv()));

    expect(result.current.isCleanPreview).toBe(false);
  });

  it("says the file is too large when the server answers 413", async () => {
    vi.mocked(previewBorrowerFile).mockRejectedValue(new ApiError(413, "Payload Too Large"));
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(csv()));

    expect(result.current.state).toEqual({
      kind: "failed",
      message: "That file is larger than 1 MB. Upload a smaller borrower list.",
    });
    expect(result.current.isCleanPreview).toBe(false);
  });

  it("gives a general message when the check fails for any other reason", async () => {
    vi.mocked(previewBorrowerFile).mockRejectedValue(new ApiError(500, "Server Error"));
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(csv()));

    expect(result.current.state).toEqual({ kind: "failed", message: "Couldn't check that file. Try again." });
  });

  it("gives the general message when the request itself fails, such as being offline", async () => {
    vi.mocked(previewBorrowerFile).mockRejectedValue(new TypeError("Failed to fetch"));
    const { result } = renderHook(() => useUploadPreview());

    await act(() => result.current.choose(csv()));

    expect(result.current.state).toEqual({ kind: "failed", message: "Couldn't check that file. Try again." });
  });

  it("recovers from a failed check when another file is chosen", async () => {
    vi.mocked(previewBorrowerFile).mockRejectedValueOnce(new ApiError(413, "Payload Too Large")).mockResolvedValueOnce(cleanPreview);
    const { result } = renderHook(() => useUploadPreview());
    await act(() => result.current.choose(csv("big.csv")));

    await act(() => result.current.choose(csv("small.csv")));

    expect(result.current.isCleanPreview).toBe(true);
  });

  it("shows the preview of the latest file when an earlier file's check finishes last", async () => {
    const slowFirst = deferred<UploadPreview>();
    vi.mocked(previewBorrowerFile).mockReturnValueOnce(slowFirst.promise).mockResolvedValueOnce(previewWithErrors);
    const { result } = renderHook(() => useUploadPreview());

    await act(async () => {
      void result.current.choose(csv("first.csv"));
      await result.current.choose(csv("second.csv"));
    });
    await act(async () => slowFirst.resolve(cleanPreview));

    expect(result.current.state).toEqual({ kind: "ready", preview: previewWithErrors });
    expect(result.current.isCleanPreview).toBe(false);
  });
});
