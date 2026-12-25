"use client";

import { OctagonX, Play } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import type { CampaignStatus } from "@/lib/api-schemas";
import { startRun, stopRun } from "./campaign-upload-api";

const FAILURE_MESSAGES: Record<string, string> = {
  run_in_progress: "Another campaign run is in progress",
  campaign_finished: "Every borrower in this campaign is done",
  not_running: "This campaign isn't running",
};
const START_FAILED_MESSAGE = "Couldn't start the run. Try again.";
const STOP_FAILED_MESSAGE = "Couldn't stop the run. Try again.";

function failureMessage(failure: unknown, fallback: string): string {
  if (!(failure instanceof ApiError) || failure.status !== 409) return fallback;
  const code = (failure.body as { code?: string } | null)?.code ?? "";
  return FAILURE_MESSAGES[code] ?? (failure.message || fallback);
}

type RunControlsProps = { campaignId: string; status: CampaignStatus; onChanged: () => void };

export function RunControls({ campaignId, status, onChanged }: RunControlsProps) {
  const [isBusy, setIsBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function perform(action: (campaignId: string) => Promise<void>, fallback: string) {
    setIsBusy(true);
    setMessage(null);
    try {
      await action(campaignId);
      onChanged();
    } catch (failure) {
      setMessage(failureMessage(failure, fallback));
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1">
      {status === "running" ? (
        <Button size="lg" variant="destructive" disabled={isBusy} onClick={() => perform(stopRun, STOP_FAILED_MESSAGE)}>
          <OctagonX aria-hidden />
          Stop run
        </Button>
      ) : null}
      {status === "ready" || status === "stopped" ? (
        <Button size="lg" disabled={isBusy} onClick={() => perform(startRun, START_FAILED_MESSAGE)}>
          <Play aria-hidden />
          Start run
        </Button>
      ) : null}
      {message ? (
        <p role="alert" className="text-sm text-danger">
          {message}
        </p>
      ) : null}
    </div>
  );
}
