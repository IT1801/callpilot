"use client";

import { Headset, TriangleAlert } from "lucide-react";
import { useCallback, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { useNow } from "@/features/calls/use-now";
import { TakeoverAnnouncer } from "@/features/takeover/takeover-announcer";
import { isTakeoverInProgress } from "@/features/takeover/takeover-state";
import { TakeoverView } from "@/features/takeover/takeover-view";
import { useTakeover } from "@/features/takeover/use-takeover";
import { apiGet } from "@/lib/api";
import type { EscalationCard as EscalationCardData } from "@/lib/api-schemas";
import { useRemoteData } from "@/lib/use-remote-data";
import { useServerEvents, type ServerEvent } from "@/lib/use-server-events";
import { EscalationCard } from "./escalation-card";
import { HandoverPacket } from "./handover-packet";
import { EmptyInbox, NoSelection } from "./inbox-states";
import { useInboxNavigation } from "./use-inbox-navigation";
import { receiveNow } from "./wait-clock";

const loadInbox = () => receiveNow(apiGet<EscalationCardData[]>("/escalations"));

function ReconnectingBanner() {
  return (
    <p role="status" className="mb-3 flex items-center gap-1.5 rounded-md border border-warning/25 bg-warning-tint px-3 py-2 text-sm text-warning">
      <TriangleAlert className="size-3.5" aria-hidden />
      Live updates paused. Reconnecting…
    </p>
  );
}

function arrivalAnnouncement(event: ServerEvent): string {
  const kind = event.isUrgent ? "urgent escalation" : "escalation";
  return `New ${kind} from ${event.customerName}`;
}

function ArrivalAnnouncement({ announcement }: { announcement: { id: string; text: string } | null }) {
  return (
    <p role="status" aria-live="polite" className="sr-only">
      {announcement && <span key={announcement.id}>{announcement.text}</span>}
    </p>
  );
}

function LiveCallBanner({ customerName, onShow }: { customerName: string; onShow: () => void }) {
  return (
    <p className="mb-3 flex items-center gap-2 rounded-md border border-live/25 bg-live-tint px-3 py-2 text-sm text-live">
      <Headset className="size-3.5" aria-hidden />
      You&apos;re on a live call with {customerName}.
      <Button variant="outline" onClick={onShow}>
        Go to live call
      </Button>
    </p>
  );
}

type InboxListProps = {
  escalations: EscalationCardData[];
  receivedAtMs: number;
  selectedId: string | null;
  newIds: ReadonlySet<string>;
  onSelect: (escalationId: string) => void;
};

function InboxList({ escalations, receivedAtMs, selectedId, newIds, onSelect }: InboxListProps) {
  const nowMs = useNow(true);
  const listRef = useRef<HTMLUListElement>(null);
  const ids = useMemo(() => escalations.map((escalation) => escalation.id), [escalations]);
  useInboxNavigation(listRef, ids, selectedId, onSelect);
  return (
    <>
      <ul ref={listRef} aria-keyshortcuts="J K" className="flex flex-col gap-2 p-3 pb-2">
        {escalations.map((escalation) => (
          <EscalationCard
            key={escalation.id}
            escalation={escalation}
            receivedAtMs={receivedAtMs}
            nowMs={nowMs}
            isSelected={escalation.id === selectedId}
            isNew={newIds.has(escalation.id)}
            onSelect={() => onSelect(escalation.id)}
          />
        ))}
      </ul>
      <p className="hidden px-3 pb-3 text-xs text-muted-foreground md:block">
        <kbd className="font-mono">J</kbd> next · <kbd className="font-mono">K</kbd> previous
      </p>
    </>
  );
}

export function EscalationInbox() {
  const { data: inbox, error, isLoading, reload } = useRemoteData(loadInbox);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newIds, setNewIds] = useState<ReadonlySet<string>>(new Set());
  const [announcement, setAnnouncement] = useState<{ id: string; text: string } | null>(null);
  const [detailRefreshToken, setDetailRefreshToken] = useState(0);
  const nowMs = useNow(selectedId !== null);
  const takeover = useTakeover();
  const { handleServerEvent: noteTakeoverEvent } = takeover;

  const handleServerEvent = useCallback(
    (event: ServerEvent) => {
      noteTakeoverEvent(event);
      if (!event.type.startsWith("escalation.")) return;
      reload();
      if (event.type === "escalation.updated") setDetailRefreshToken((token) => token + 1);
      if (event.type !== "escalation.created" || !event.escalationId) return;
      const escalationId = event.escalationId;
      setNewIds((current) => new Set(current).add(escalationId));
      setAnnouncement({ id: escalationId, text: arrivalAnnouncement(event) });
    },
    [reload, noteTakeoverEvent],
  );
  const { isConnected } = useServerEvents(handleServerEvent);

  function selectEscalation(escalationId: string) {
    setSelectedId(escalationId);
    setNewIds((current) => new Set([...current].filter((id) => id !== escalationId)));
  }

  const active = takeover.state.active;
  const isShowingTakeover = active !== null && selectedId === active.escalationId;

  function leaveFinishedTakeover() {
    takeover.dismiss();
    setSelectedId(null);
  }

  return (
    <section aria-labelledby="escalations-heading">
      <h1 id="escalations-heading" className="mb-4 font-heading text-xl font-semibold">
        Escalations
      </h1>
      <ArrivalAnnouncement announcement={announcement} />
      <TakeoverAnnouncer announcement={takeover.state.announcement} />
      {isConnected ? null : <ReconnectingBanner />}
      {active && isTakeoverInProgress(takeover.state) && !isShowingTakeover ? (
        <LiveCallBanner customerName={active.customerName} onShow={() => setSelectedId(active.escalationId)} />
      ) : null}
      <div className="grid overflow-hidden rounded-lg border border-border bg-surface md:grid-cols-[22.5rem_1fr]">
        <div className="border-b border-border bg-background md:border-r md:border-b-0">
          {isLoading ? <LoadingRows /> : null}
          {!isLoading && error && !inbox ? <PanelError message="Couldn't load escalations" onRetry={reload} /> : null}
          {inbox && inbox.payload.length === 0 ? <EmptyInbox /> : null}
          {inbox && inbox.payload.length > 0 ? (
            <InboxList
              escalations={inbox.payload}
              receivedAtMs={inbox.receivedAtMs}
              selectedId={selectedId}
              newIds={newIds}
              onSelect={selectEscalation}
            />
          ) : null}
        </div>
        <div className="min-w-0">
          {isShowingTakeover ? <TakeoverView takeover={takeover} onDismiss={leaveFinishedTakeover} /> : null}
          {selectedId && !isShowingTakeover ? (
            <HandoverPacket
              key={selectedId}
              escalationId={selectedId}
              refreshToken={detailRefreshToken}
              nowMs={nowMs}
              takeover={takeover}
            />
          ) : null}
          {selectedId ? null : <NoSelection />}
        </div>
      </div>
    </section>
  );
}
