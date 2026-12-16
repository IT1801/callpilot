import { Inbox } from "lucide-react";

export function EmptyInbox() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <Inbox className="size-6 text-muted-foreground" aria-hidden />
      <h2 className="font-heading text-lg font-semibold">No escalations waiting</h2>
      <p className="max-w-prose text-sm text-muted-foreground">
        When a caller needs a person, the escalation appears here with a summary of the call.
      </p>
    </div>
  );
}

export function NoSelection() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <h2 className="font-heading text-lg font-semibold">Select an escalation</h2>
      <p className="max-w-prose text-sm text-muted-foreground">
        The handover summary shows what the caller already told CallPilot, so they don&apos;t have to repeat it.
      </p>
    </div>
  );
}
