"use client";

import { Clock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { apiGet } from "@/lib/api";
import type { CampaignClock } from "@/lib/api-schemas";
import { formatIstDate, formatIstTime } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";

const loadClock = () => apiGet<CampaignClock>("/campaigns/clock");

export function DemoClockBadge() {
  const { data: clock } = useRemoteData(loadClock);
  if (!clock?.isShifted) return null;
  return (
    <Badge tone="warning">
      <Clock aria-hidden />
      Dev only: demo clock shifted
      <time dateTime={clock.nowIst} className="font-mono normal-case">
        {formatIstDate(clock.nowIst)} {formatIstTime(clock.nowIst)} IST
      </time>
    </Badge>
  );
}
