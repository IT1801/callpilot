import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { CampaignStatus } from "@/lib/api-schemas";
import { RunControls } from "./run-controls";

const apiPost = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiPost: (...args: unknown[]) => apiPost(...args),
}));

const startButton = () => screen.getByRole("button", { name: "Start run" });
const stopButton = () => screen.getByRole("button", { name: "Stop run" });

function renderControls(status: CampaignStatus) {
  const onChanged = vi.fn();
  render(<RunControls campaignId="camp-1" status={status} onChanged={onChanged} />);
  return onChanged;
}

function refusal(status: number, code: string, message: string) {
  return new ApiError(status, message, { code, message });
}

describe("RunControls", () => {
  beforeEach(() => {
    apiPost.mockReset();
  });

  describe("which button is offered", () => {
    it.each(["ready", "stopped"] as const)("offers Start run, and no Stop run, on a %s campaign", (status) => {
      renderControls(status);

      expect(startButton()).toBeEnabled();
      expect(screen.queryByRole("button", { name: "Stop run" })).not.toBeInTheDocument();
    });

    it("offers Stop run, and no Start run, on a running campaign", () => {
      renderControls("running");

      expect(stopButton()).toBeEnabled();
      expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
    });

    it("offers nothing on a finished campaign", () => {
      renderControls("finished");

      expect(screen.queryByRole("button")).not.toBeInTheDocument();
    });
  });

  describe("starting and stopping", () => {
    it("starts the run for this campaign and reports the change", async () => {
      apiPost.mockResolvedValue(undefined);
      const onChanged = renderControls("ready");

      await userEvent.click(startButton());

      expect(apiPost).toHaveBeenCalledWith("/campaigns/camp-1/run");
      expect(onChanged).toHaveBeenCalledTimes(1);
    });

    it("stops the run for this campaign and reports the change", async () => {
      apiPost.mockResolvedValue(undefined);
      const onChanged = renderControls("running");

      await userEvent.click(stopButton());

      expect(apiPost).toHaveBeenCalledWith("/campaigns/camp-1/stop");
      expect(onChanged).toHaveBeenCalledTimes(1);
    });

    it("does not report a change when the request is refused", async () => {
      apiPost.mockRejectedValue(refusal(409, "run_in_progress", "Another campaign run is in progress"));
      const onChanged = renderControls("ready");

      await userEvent.click(startButton());
      await screen.findByRole("alert");

      expect(onChanged).not.toHaveBeenCalled();
    });
  });

  describe("refusals", () => {
    it("says another run is in progress when starting is refused for that reason", async () => {
      apiPost.mockRejectedValue(refusal(409, "run_in_progress", "server wording"));
      renderControls("ready");

      await userEvent.click(startButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Another campaign run is in progress");
    });

    it("says every borrower is done when the campaign is already finished", async () => {
      apiPost.mockRejectedValue(refusal(409, "campaign_finished", "server wording"));
      renderControls("stopped");

      await userEvent.click(startButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Every borrower in this campaign is done");
    });

    it("says the campaign isn't running when stopping is refused for that reason", async () => {
      apiPost.mockRejectedValue(refusal(409, "not_running", "This campaign is not running"));
      renderControls("running");

      await userEvent.click(stopButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("This campaign isn't running");
    });

    it("uses the server's message for a 409 with a code it doesn't know", async () => {
      apiPost.mockRejectedValue(refusal(409, "something_new", "Try later"));
      renderControls("ready");

      await userEvent.click(startButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Try later");
    });

    it("shows a general message when starting fails for another reason", async () => {
      apiPost.mockRejectedValue(new ApiError(500, "Server Error"));
      renderControls("ready");

      await userEvent.click(startButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't start the run. Try again.");
    });

    it("shows a general message when stopping fails for another reason", async () => {
      apiPost.mockRejectedValue(new Error("network down"));
      renderControls("running");

      await userEvent.click(stopButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't stop the run. Try again.");
    });

    it("clears the message when the user tries again", async () => {
      apiPost.mockRejectedValueOnce(new ApiError(500, "Server Error")).mockResolvedValueOnce(undefined);
      renderControls("ready");
      await userEvent.click(startButton());
      await screen.findByRole("alert");

      await userEvent.click(startButton());

      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });

  describe("while a request is in flight", () => {
    it("disables Start run until the request settles", async () => {
      let settle: () => void = () => {};
      apiPost.mockReturnValue(new Promise<void>((resolve) => (settle = resolve)));
      renderControls("ready");

      await userEvent.click(startButton());

      expect(startButton()).toBeDisabled();
      settle();
      expect(await screen.findByRole("button", { name: "Start run" })).toBeEnabled();
    });

    it("disables Stop run until the request settles", async () => {
      let settle: () => void = () => {};
      apiPost.mockReturnValue(new Promise<void>((resolve) => (settle = resolve)));
      renderControls("running");

      await userEvent.click(stopButton());

      expect(stopButton()).toBeDisabled();
      settle();
      expect(await screen.findByRole("button", { name: "Stop run" })).toBeEnabled();
    });

    it("sends only one request when the button is pressed twice", async () => {
      apiPost.mockReturnValue(new Promise(() => {}));
      renderControls("ready");

      await userEvent.click(startButton());
      await userEvent.click(startButton());

      expect(apiPost).toHaveBeenCalledTimes(1);
    });
  });
});
