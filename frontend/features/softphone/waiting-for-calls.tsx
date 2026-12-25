import { PhoneIncoming, WifiOff } from "lucide-react";

export function WaitingForCalls({ isListening }: { isListening: boolean }) {
  return (
    <section aria-label="Phone status" className="flex flex-col items-center gap-2 rounded-lg border border-border bg-surface px-4 py-10 text-center">
      <PhoneIncoming className="size-8 text-muted-foreground" aria-hidden />
      <p role="status" className="text-lg font-semibold">
        Waiting for calls
      </p>
      {isListening ? null : (
        <p className="flex items-center gap-1.5 text-sm text-warning">
          <WifiOff className="size-3.5" aria-hidden />
          Connecting to the phone line…
        </p>
      )}
    </section>
  );
}
