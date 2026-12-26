import { CalendarClock, CircleCheck, CircleDashed, CircleDot, PhoneCall, PhoneOutgoing } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { BorrowerRow, PromiseSummary } from "@/lib/api-schemas";
import { formatIstDate, formatIstTime, formatRupees } from "@/lib/format";
import { detailLabel, NOT_CALLED_LABEL, outcomeLabel } from "./outcome-labels";

function PromiseOutcome({ promise }: { promise: PromiseSummary }) {
  return (
    <span className="flex flex-col items-start gap-0.5">
      <Badge tone="success" className="h-auto min-h-5 whitespace-normal normal-case">
        <CircleCheck aria-hidden />
        Promise to pay {formatRupees(promise.amountRupees)} · {formatIstDate(promise.promisedFor)}
      </Badge>
      {promise.isPartial ? (
        <Badge tone="warning">
          <CircleDot aria-hidden />
          Partial
        </Badge>
      ) : null}
    </span>
  );
}

function Eligibility({ borrower }: { borrower: BorrowerRow }) {
  const { skipReason, nextEligibleIst } = borrower;
  if (!skipReason && !nextEligibleIst) return null;
  return (
    <span className="flex flex-col gap-0.5">
      {skipReason ? (
        <Badge tone="warning" className="h-auto min-h-5 whitespace-normal normal-case">
          <CalendarClock aria-hidden />
          {skipReason}
        </Badge>
      ) : null}
      {nextEligibleIst ? (
        <span className="text-xs text-muted-foreground">
          Next: {formatIstDate(nextEligibleIst)} {formatIstTime(nextEligibleIst)} IST
        </span>
      ) : null}
    </span>
  );
}

function AttemptOutcome({ outcome, detail }: { outcome: string; detail: string | null }) {
  return (
    <span className="flex flex-col gap-0.5">
      <Badge tone="neutral" className="h-auto min-h-5 whitespace-normal normal-case">
        <PhoneCall aria-hidden />
        {outcomeLabel(outcome)}
      </Badge>
      {detail ? <span className="text-xs text-muted-foreground">{detailLabel(detail)}</span> : null}
    </span>
  );
}

function CallingOutcome() {
  return (
    <Badge tone="live">
      <PhoneOutgoing aria-hidden />
      Calling…
    </Badge>
  );
}

function LastOutcome({ borrower }: { borrower: BorrowerRow }) {
  if (borrower.promise) return <PromiseOutcome promise={borrower.promise} />;
  if (borrower.lastOutcome) return <AttemptOutcome outcome={borrower.lastOutcome} detail={borrower.lastDetail} />;
  if (borrower.isBeingCalled) return <CallingOutcome />;
  return (
    <Badge tone="neutral">
      <CircleDashed aria-hidden />
      {NOT_CALLED_LABEL}
    </Badge>
  );
}

export function BorrowerOutcome({ borrower }: { borrower: BorrowerRow }) {
  return (
    <span className="flex flex-col gap-1.5">
      <LastOutcome borrower={borrower} />
      <Eligibility borrower={borrower} />
    </span>
  );
}
