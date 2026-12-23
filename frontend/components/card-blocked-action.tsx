"use client";

import { Check, CircleCheck, Copy, CreditCard } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { BlockedCard, CardBlockedAction } from "@/lib/api-schemas";

const COPIED_FEEDBACK_MS = 2000;
const COPIED_MESSAGE = "Reference copied";
const COPY_FAILED_MESSAGE = "Couldn't copy the reference";

const describeCard = ({ type, lastFour }: BlockedCard) => `${type === "debit" ? "Debit" : "Credit"} card ending ${lastFour}`;

function CopyReferenceButton({ reference }: { reference: string }) {
  const [feedback, setFeedback] = useState<string>("");
  const hasCopied = feedback === COPIED_MESSAGE;

  async function copy() {
    try {
      await navigator.clipboard.writeText(reference);
      setFeedback(COPIED_MESSAGE);
    } catch {
      setFeedback(COPY_FAILED_MESSAGE);
    }
    setTimeout(() => setFeedback(""), COPIED_FEEDBACK_MS);
  }

  return (
    <>
      <Button variant="outline" size="icon" onClick={copy} aria-label={`Copy reference ${reference}`}>
        {hasCopied ? <Check aria-hidden /> : <Copy aria-hidden />}
      </Button>
      <span role="status" className="sr-only">
        {feedback}
      </span>
    </>
  );
}

export function CardBlockedActionCard({ action }: { action: CardBlockedAction }) {
  return (
    <div className="mt-2 flex flex-col gap-1.5 rounded-md border border-border bg-surface-2 p-2" data-testid="card-blocked-action">
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-sm font-medium">
          <CreditCard className="size-4" aria-hidden />
          Card blocked
        </p>
        <Badge tone="success">
          <CircleCheck aria-hidden />
          Blocked
        </Badge>
      </div>
      <ul className="text-sm">
        {action.cards.map((card) => (
          <li key={`${card.type}-${card.lastFour}`}>{describeCard(card)}</li>
        ))}
      </ul>
      <div className="flex items-center gap-2">
        <span className="font-mono text-sm">{action.reference}</span>
        <CopyReferenceButton reference={action.reference} />
      </div>
    </div>
  );
}
