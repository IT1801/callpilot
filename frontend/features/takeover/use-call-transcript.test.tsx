import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useCallTranscript } from "./use-call-transcript";

const apiGet = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

const turn = (speaker: string, text: string) => ({ speaker, text, offsetMs: 0 });

describe("call transcript", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("has no lines until the call has loaded", () => {
    apiGet.mockReturnValue(new Promise(() => {}));

    const view = renderHook(() => useCallTranscript("call-1", 0));

    expect(view.result.current).toEqual([]);
  });

  it("loads the turns of the call, supervisor turns included", async () => {
    apiGet.mockResolvedValue({ turns: [turn("customer", "hello"), turn("supervisor", "Hi, this is Priya")] });

    const view = renderHook(() => useCallTranscript("call-1", 0));

    await waitFor(() => expect(view.result.current).toHaveLength(2));
    expect(apiGet).toHaveBeenCalledWith("/calls/call-1");
    expect(view.result.current[1]).toMatchObject({ speaker: "supervisor", text: "Hi, this is Priya" });
  });

  it("loads again when the refresh token changes, so new turns appear", async () => {
    apiGet.mockResolvedValueOnce({ turns: [turn("customer", "hello")] });
    apiGet.mockResolvedValueOnce({ turns: [turn("customer", "hello"), turn("supervisor", "Hi")] });
    const view = renderHook(({ token }) => useCallTranscript("call-1", token), { initialProps: { token: 0 } });
    await waitFor(() => expect(view.result.current).toHaveLength(1));

    view.rerender({ token: 1 });

    await waitFor(() => expect(view.result.current).toHaveLength(2));
  });

  it("keeps showing the lines it has when a refresh fails", async () => {
    apiGet.mockResolvedValueOnce({ turns: [turn("customer", "hello")] });
    apiGet.mockRejectedValueOnce(new Error("offline"));
    const view = renderHook(({ token }) => useCallTranscript("call-1", token), { initialProps: { token: 0 } });
    await waitFor(() => expect(view.result.current).toHaveLength(1));

    view.rerender({ token: 1 });
    await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2));

    expect(view.result.current).toHaveLength(1);
  });
});
