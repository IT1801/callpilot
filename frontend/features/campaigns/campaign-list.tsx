"use client";

import { Megaphone, Plus } from "lucide-react";
import Link from "next/link";
import { apiGet } from "@/lib/api";
import type { CampaignSummary } from "@/lib/api-schemas";
import { buttonVariants } from "@/components/ui/button";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { formatIstDate, formatIstTime } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";
import { DemoClockBadge } from "./demo-clock-badge";
import { CampaignStatusBadge } from "./campaign-status-badge";

const loadCampaigns = () => apiGet<CampaignSummary[]>("/campaigns");

export function NewCampaignLink() {
  return (
    <Link href="/campaigns/new" className={buttonVariants()}>
      <Plus aria-hidden />
      New campaign
    </Link>
  );
}

function EmptyCampaigns() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <Megaphone className="size-6 text-muted-foreground" aria-hidden />
      <h2 className="font-heading text-lg font-semibold">No campaigns yet</h2>
      <p className="max-w-prose text-sm text-muted-foreground">
        Upload a borrower list to create your first reminder campaign.
      </p>
      <NewCampaignLink />
    </div>
  );
}

function CampaignRow({ campaign }: { campaign: CampaignSummary }) {
  return (
    <li className="flex min-h-11 items-center justify-between gap-3 px-3 py-2 hover:bg-surface-2">
      <div className="min-w-0">
        <Link href={`/campaigns/${campaign.id}`} className="font-medium hover:underline">
          {campaign.name}
        </Link>
        <p className="text-xs text-muted-foreground">
          {campaign.borrowerCount} {campaign.borrowerCount === 1 ? "borrower" : "borrowers"} · created {formatIstDate(campaign.createdAtIst)} {formatIstTime(campaign.createdAtIst)} IST
        </p>
      </div>
      <CampaignStatusBadge status={campaign.status} />
    </li>
  );
}

export function CampaignList() {
  const { data: campaigns, error, isLoading, reload } = useRemoteData(loadCampaigns);

  return (
    <section aria-labelledby="campaigns-heading">
      <div className="mb-4 flex items-center justify-between gap-2">
        <h1 id="campaigns-heading" className="font-heading text-xl font-semibold">
          Campaigns
        </h1>
        {campaigns && campaigns.length > 0 ? <NewCampaignLink /> : null}
      </div>
      <div className="mb-3 empty:hidden">
        <DemoClockBadge />
      </div>
      <div className="overflow-hidden rounded-lg border border-border bg-surface">
        {isLoading ? <LoadingRows /> : null}
        {!isLoading && error && !campaigns ? (
          <PanelError message="Couldn't load campaigns" onRetry={reload} />
        ) : null}
        {campaigns && campaigns.length === 0 ? <EmptyCampaigns /> : null}
        {campaigns && campaigns.length > 0 ? (
          <ul className="divide-y divide-border">
            {campaigns.map((campaign) => (
              <CampaignRow key={campaign.id} campaign={campaign} />
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}
