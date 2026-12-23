"use client";

import { ShieldCheck } from "lucide-react";
import { apiGet } from "@/lib/api";
import type { CardBlockReason, CardBlockRow } from "@/lib/api-schemas";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { useRemoteData } from "@/lib/use-remote-data";
import { CustomerCell, IstTimeCell, SecurityRow, SecurityTable, TextCell } from "./security-table";

const loadCardBlocks = () => apiGet<CardBlockRow[]>("/card-security/blocks");

const COLUMN_LABELS = ["Time (IST)", "Customer", "Card", "Reason", "Reference"];

const REASON_LABELS: Record<CardBlockReason, string> = {
  lost: "Lost",
  stolen: "Stolen",
  suspected_fraud: "Suspected fraud",
};

const CARD_TYPE_LABELS = { debit: "Debit", credit: "Credit" } as const;

function describeCard({ cardType, lastFour }: CardBlockRow): string {
  return `${CARD_TYPE_LABELS[cardType]} ending ${lastFour}`;
}

function EmptyCardBlocks() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <ShieldCheck className="size-6 text-muted-foreground" aria-hidden />
      <h2 className="font-heading text-lg font-semibold">No card blocks yet</h2>
      <p className="max-w-prose text-sm text-muted-foreground">Blocked cards appear here with their reference.</p>
    </div>
  );
}

function CardBlockTableRow({ block }: { block: CardBlockRow }) {
  return (
    <SecurityRow>
      <IstTimeCell isoTimestamp={block.blockedAtIst} />
      <CustomerCell callId={block.callId} customerName={block.customerName} />
      <TextCell>{describeCard(block)}</TextCell>
      <TextCell>{REASON_LABELS[block.reason]}</TextCell>
      <TextCell mono>{block.reference}</TextCell>
    </SecurityRow>
  );
}

export function CardBlocksTable() {
  const { data: blocks, error, isLoading, reload } = useRemoteData(loadCardBlocks);
  if (isLoading) return <LoadingRows />;
  if (error && !blocks) return <PanelError message="Couldn't load card blocks" onRetry={reload} />;
  if (!blocks || blocks.length === 0) return <EmptyCardBlocks />;
  return (
    <SecurityTable columnLabels={COLUMN_LABELS}>
      {blocks.map((block) => (
        <CardBlockTableRow key={`${block.reference}-${block.lastFour}-${block.cardType}`} block={block} />
      ))}
    </SecurityTable>
  );
}
