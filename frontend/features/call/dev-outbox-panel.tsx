import { MessageSquareText, TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { OutboxMessage } from "@/lib/api-schemas";
import { formatIstTime } from "@/lib/format";

function OutboxEntry({ message }: { message: OutboxMessage }) {
  return (
    <li className="rounded-md border border-border bg-surface-2 p-2">
      <p className="flex justify-between gap-2 text-xs text-muted-foreground">
        <span className="font-mono">To {message.toMaskedPhone}</span>
        <time dateTime={message.sentAt} className="font-mono">
          {formatIstTime(message.sentAt)} IST
        </time>
      </p>
      <p className="mt-1 font-mono text-sm break-words whitespace-pre-wrap">{message.body}</p>
    </li>
  );
}

export function DevOutboxPanel({ messages }: { messages: OutboxMessage[] }) {
  return (
    <section aria-labelledby="dev-outbox-title" className="rounded-lg border border-border bg-surface p-3">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 id="dev-outbox-title" className="flex items-center gap-1.5 text-md font-semibold">
          <MessageSquareText className="size-4" aria-hidden />
          Text messages
        </h2>
        <Badge tone="warning">
          <TriangleAlert aria-hidden />
          Dev only
        </Badge>
      </div>
      <div aria-live="polite">
        {messages.length === 0 ? (
          <p className="text-sm text-muted-foreground">No texts have been sent to this customer yet.</p>
        ) : (
          <ul aria-label="Sent text messages" className="flex flex-col gap-2">
            {messages.map((message) => (
              <OutboxEntry key={message.id} message={message} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
