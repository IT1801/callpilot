"use client";

import { ShieldCheck } from "lucide-react";
import { apiGet } from "@/lib/api";
import type { FailedAttemptRow } from "@/lib/api-schemas";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { useRemoteData } from "@/lib/use-remote-data";
import { CustomerCell, IstTimeCell, SecurityRow, SecurityTable, TextCell } from "./security-table";

const loadFailedAttempts = () => apiGet<FailedAttemptRow[]>("/card-security/failed-verifications");

const COLUMN_LABELS = ["Time (IST)", "Customer", "Call type", "Failed step"];

function EmptyFailedAttempts() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <ShieldCheck className="size-6 text-muted-foreground" aria-hidden />
      <h2 className="font-heading text-lg font-semibold">No failed verification attempts</h2>
      <p className="max-w-prose text-sm text-muted-foreground">
        Callers who fail a verification step appear here.
      </p>
    </div>
  );
}

function FailedAttemptTableRow({ attempt }: { attempt: FailedAttemptRow }) {
  return (
    <SecurityRow>
      <IstTimeCell isoTimestamp={attempt.atIst} />
      <CustomerCell callId={attempt.callId} customerName={attempt.customerName} />
      <TextCell>{attempt.callType}</TextCell>
      <TextCell>{attempt.failedStep}</TextCell>
    </SecurityRow>
  );
}

export function FailedAttemptsTable() {
  const { data: attempts, error, isLoading, reload } = useRemoteData(loadFailedAttempts);
  if (isLoading) return <LoadingRows />;
  if (error && !attempts) return <PanelError message="Couldn't load failed verification attempts" onRetry={reload} />;
  if (!attempts || attempts.length === 0) return <EmptyFailedAttempts />;
  return (
    <SecurityTable columnLabels={COLUMN_LABELS}>
      {attempts.map((attempt, index) => (
        <FailedAttemptTableRow key={`${attempt.callId}-${attempt.atIst}-${index}`} attempt={attempt} />
      ))}
    </SecurityTable>
  );
}
