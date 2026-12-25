"use client";

import { ArrowLeft, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useCallback } from "react";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { apiGet } from "@/lib/api";
import type { CampaignDetail } from "@/lib/api-schemas";
import { useRemoteData } from "@/lib/use-remote-data";
import { useServerEvents } from "@/lib/use-server-events";
import { BorrowerTable } from "./borrower-table";
import { CampaignStatusBadge } from "./campaign-status-badge";
import { CampaignProgress } from "./campaign-progress";
import { DemoClockBadge } from "./demo-clock-badge";
import { RunControls } from "./run-controls";
import { useOutcomeAnnouncement } from "./use-outcome-announcement";

function ReconnectingBanner() {
  return (
    <p role="status" className="mb-3 flex items-center gap-1.5 rounded-md border border-warning/25 bg-warning-tint px-3 py-2 text-sm text-warning">
      <TriangleAlert className="size-3.5" aria-hidden />
      Live updates paused. Reconnecting…
    </p>
  );
}

function DetailHeader({ detail, onChanged }: { detail: CampaignDetail; onChanged: () => void }) {
  const { campaign } = detail;
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div className="flex flex-col gap-1">
        <h1 id="campaign-heading" className="font-heading text-xl font-semibold">
          {campaign.name}
        </h1>
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <CampaignStatusBadge status={campaign.status} />
        </p>
        <DemoClockBadge />
      </div>
      <RunControls campaignId={campaign.id} status={campaign.status} onChanged={onChanged} />
    </div>
  );
}

export function CampaignDetailView({ campaignId }: { campaignId: string }) {
  const load = useCallback(() => apiGet<CampaignDetail>(`/campaigns/${encodeURIComponent(campaignId)}`), [campaignId]);
  const { data: detail, error, isLoading, reload } = useRemoteData(load);
  const { isConnected } = useServerEvents(
    useCallback(
      (event) => event.type === "campaign.updated" && event.campaignId === campaignId && reload(),
      [campaignId, reload],
    ),
  );

  const announcement = useOutcomeAnnouncement(detail?.borrowers);

  return (
    <section aria-labelledby="campaign-heading">
      <Link href="/campaigns" className="mb-3 inline-flex min-h-8 items-center gap-1 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="size-3.5" aria-hidden />
        All campaigns
      </Link>
      {isConnected ? null : <ReconnectingBanner />}
      {detail ? <DetailHeader detail={detail} onChanged={reload} /> : <h1 id="campaign-heading" className="sr-only">Campaign</h1>}
      {detail ? <CampaignProgress detail={detail} /> : null}
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <div className="overflow-x-auto rounded-lg border border-border bg-surface">
        {isLoading ? <LoadingRows /> : null}
        {!isLoading && error && !detail ? <PanelError message="Couldn't load this campaign" onRetry={reload} /> : null}
        {detail ? <BorrowerTable borrowers={detail.borrowers} /> : null}
      </div>
    </section>
  );
}
