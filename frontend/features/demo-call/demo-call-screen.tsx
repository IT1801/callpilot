"use client";

import { Phone, PhoneOff } from "lucide-react";
import { useState } from "react";
import { TierBadge } from "@/components/status-badge";
import { Transcript } from "@/components/transcript";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiGet } from "@/lib/api";
import type { DemoConfig, DemoCustomer } from "@/lib/api-schemas";
import { ThemeToggle } from "@/features/theme/theme-toggle";
import { useRemoteData } from "@/lib/use-remote-data";
import { CallingAsSelector } from "./calling-as-selector";
import { getCallControls, isCallInProgress } from "./call-controls";
import type { CallPhase } from "@/features/call/use-call-socket";
import { DevOutboxPanel } from "@/features/call/dev-outbox-panel";
import { FakeUtteranceForm } from "@/features/call/fake-utterance-form";
import { DtmfSentStatus, Keypad } from "@/features/call/keypad";
import { useDemoCall } from "./use-demo-call";
import { useDevOutbox } from "@/features/call/use-dev-outbox";

const START_REASON_ID = "start-call-reason";

const loadCustomers = () => apiGet<DemoCustomer[]>("/demo/customers");
const loadConfig = () => apiGet<DemoConfig>("/demo/config");

const PHASE_LABELS: Record<CallPhase, string> = {
  idle: "Ready to call",
  connecting: "Connecting…",
  live: "Call in progress",
  ended: "Call ended",
  error: "Call could not start",
};

function CallStatusLine({ phase, errorMessage }: { phase: CallPhase; errorMessage: string | null }) {
  return (
    <p role="status" className="text-sm text-muted-foreground">
      {errorMessage ?? PHASE_LABELS[phase]}
    </p>
  );
}

type DemoCallPanelProps = { customers: DemoCustomer[]; config: DemoConfig };

function DemoCallPanel({ customers, config: { fakeProviders, devOutbox } }: DemoCallPanelProps) {
  const [customerId, setCustomerId] = useState<string | null>(null);
  const call = useDemoCall({ usesMicrophone: !fakeProviders });
  const controls = getCallControls(customerId, call.phase);
  const outbox = useDevOutbox(devOutbox ? customerId : null, isCallInProgress(call.phase));

  return (
    <div className="flex flex-col gap-4">
      <CallingAsSelector
        customers={customers}
        value={customerId}
        onChange={setCustomerId}
        lockedReason={controls.selectorLockedReason}
      />
      <div className="flex flex-col gap-1.5">
        {isCallInProgress(call.phase) ? (
          <Button variant="destructive" size="lg" onClick={call.hangUp}>
            <PhoneOff aria-hidden />
            Hang up
          </Button>
        ) : (
          <Button
            size="lg"
            disabled={!controls.canStart}
            aria-describedby={START_REASON_ID}
            onClick={() => customerId && call.start(customerId)}
          >
            <Phone aria-hidden />
            Start call
          </Button>
        )}
        {controls.startBlockedReason && !isCallInProgress(call.phase) ? (
          <p id={START_REASON_ID} className="text-sm text-muted-foreground">
            {controls.startBlockedReason}
          </p>
        ) : null}
      </div>
      <CallStatusLine phase={call.phase} errorMessage={call.errorMessage} />
      {call.callState ? <TierBadge tier={call.callState.tier} /> : null}
      {call.callState?.awaitingPasscode ? <Keypad onSubmit={call.sendDtmf} /> : null}
      {call.hasSentDtmf ? <DtmfSentStatus /> : null}
      <div className="rounded-lg border border-border bg-surface p-3">
        <h2 className="mb-3 text-md font-semibold">Live transcript</h2>
        {call.transcript.length === 0 ? (
          <p className="text-sm text-muted-foreground">The conversation appears here once the call starts.</p>
        ) : (
          <Transcript lines={call.transcript} followLive className="max-h-96 min-h-48" />
        )}
      </div>
      {devOutbox && customerId && outbox.isAvailable ? <DevOutboxPanel messages={outbox.messages} /> : null}
      {fakeProviders && call.phase === "live" ? <FakeUtteranceForm onSend={call.sendFakeUtterance} /> : null}
    </div>
  );
}

export function DemoCallScreen() {
  const customers = useRemoteData(loadCustomers);
  const config = useRemoteData(loadConfig);
  const isReady = customers.data && config.data;
  const hasFailed = customers.error || config.error;

  return (
    <main className="mx-auto w-full max-w-md px-4 py-8">
      <ThemeToggle className="mb-4 ml-auto flex w-fit [&_button]:size-11" />
      <h1 className="font-heading text-xl font-semibold">Nova Bank demo call</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">
        Pick a fictional customer and start a call with the CallPilot AI assistant.
      </p>
      {isReady ? (
        <DemoCallPanel customers={customers.data!} config={config.data!} />
      ) : null}
      {!isReady && !hasFailed ? <Skeleton className="h-11 w-full" /> : null}
      {hasFailed ? (
        <p role="alert" className="text-sm text-danger">
          Couldn&apos;t load the demo. Refresh to try again.
        </p>
      ) : null}
    </main>
  );
}
