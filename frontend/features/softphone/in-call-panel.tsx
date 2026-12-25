import { Check, PhoneOff } from "lucide-react";
import { TierBadge } from "@/components/status-badge";
import { Transcript } from "@/components/transcript";
import { Button } from "@/components/ui/button";
import { DevOutboxPanel } from "@/features/call/dev-outbox-panel";
import { FakeUtteranceForm } from "@/features/call/fake-utterance-form";
import { DtmfSentStatus, Keypad } from "@/features/call/keypad";
import type { CallPhase, CallSocket } from "@/features/call/use-call-socket";
import type { DemoConfig, OutboxMessage } from "@/lib/api-schemas";

const PHASE_LABELS: Record<CallPhase, string> = {
  idle: "Ready",
  connecting: "Connecting…",
  live: "On a call with Nova Bank",
  ended: "Call ended",
  error: "Call could not start",
};

type ActiveCall = Omit<CallSocket, "connect">;

type InCallPanelProps = {
  call: ActiveCall;
  config: DemoConfig;
  outboxMessages: OutboxMessage[] | null;
  onDone: () => void;
};

function CallActions({ phase, onHangUp, onDone }: { phase: CallPhase; onHangUp: () => void; onDone: () => void }) {
  const isOver = phase === "ended" || phase === "error";
  return isOver ? (
    <Button size="lg" onClick={onDone}>
      <Check aria-hidden />
      Done
    </Button>
  ) : (
    <Button variant="destructive" size="lg" onClick={onHangUp}>
      <PhoneOff aria-hidden />
      Hang up
    </Button>
  );
}

function LiveTranscript({ call }: { call: ActiveCall }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-3">
      <h2 className="mb-3 text-md font-semibold">Live transcript</h2>
      {call.transcript.length === 0 ? (
        <p className="text-sm text-muted-foreground">The conversation appears here once the call starts.</p>
      ) : (
        <Transcript lines={call.transcript} followLive className="max-h-96 min-h-48" />
      )}
    </div>
  );
}

export function InCallPanel({ call, config, outboxMessages, onDone }: InCallPanelProps) {
  return (
    <div className="flex flex-col gap-4">
      <p role="status" className="text-sm text-muted-foreground">
        {call.errorMessage ?? PHASE_LABELS[call.phase]}
      </p>
      <CallActions phase={call.phase} onHangUp={call.hangUp} onDone={onDone} />
      {call.callState ? <TierBadge tier={call.callState.tier} /> : null}
      {call.callState?.awaitingPasscode ? <Keypad onSubmit={call.sendDtmf} /> : null}
      {call.hasSentDtmf ? <DtmfSentStatus /> : null}
      <LiveTranscript call={call} />
      {outboxMessages ? <DevOutboxPanel messages={outboxMessages} /> : null}
      {config.fakeProviders && call.phase === "live" ? <FakeUtteranceForm onSend={call.sendFakeUtterance} /> : null}
    </div>
  );
}
