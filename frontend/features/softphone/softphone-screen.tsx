"use client";

import { useState } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { useDevOutbox } from "@/features/call/use-dev-outbox";
import { ThemeToggle } from "@/features/theme/theme-toggle";
import { apiGet } from "@/lib/api";
import type { DemoConfig, DemoCustomer } from "@/lib/api-schemas";
import { useRemoteData } from "@/lib/use-remote-data";
import { InCallPanel } from "./in-call-panel";
import { IncomingCall } from "./incoming-call";
import { PhoneOwnerPicker } from "./phone-owner-picker";
import { useSoftphone } from "./use-softphone";
import { WaitingForCalls } from "./waiting-for-calls";

const loadCustomers = () => apiGet<DemoCustomer[]>("/demo/customers");
const loadConfig = () => apiGet<DemoConfig>("/demo/config");

type SoftphoneProps = { customers: DemoCustomer[]; config: DemoConfig };

function Softphone({ customers, config }: SoftphoneProps) {
  const [customerId, setCustomerId] = useState<string | null>(null);
  const phone = useSoftphone({ customerId, usesMicrophone: !config.fakeProviders });
  const outbox = useDevOutbox(config.devOutbox ? customerId : null, phone.isInCall);
  const showsOutbox = config.devOutbox && customerId !== null && outbox.isAvailable;

  function chooseOwner(id: string) {
    phone.leaveCall();
    setCustomerId(id);
  }

  return (
    <div className="flex flex-col gap-4">
      <PhoneOwnerPicker customers={customers} value={customerId} onChange={chooseOwner} isLocked={phone.isInCall} />
      {customerId && phone.view === "waiting" ? <WaitingForCalls isListening={phone.isListening} /> : null}
      {phone.view === "incoming" && phone.ring ? (
        <IncomingCall
          caller={phone.ring.caller}
          errorMessage={phone.declineError}
          onAnswer={phone.answer}
          onDecline={phone.decline}
        />
      ) : null}
      {phone.view === "call" ? (
        <InCallPanel
          call={phone.call}
          config={config}
          outboxMessages={showsOutbox ? outbox.messages : null}
          onDone={phone.leaveCall}
        />
      ) : null}
    </div>
  );
}

function LoadFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2">
      <p className="text-sm text-danger">Couldn&apos;t load the softphone.</p>
      <Button variant="outline" size="lg" onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}

export function SoftphoneScreen() {
  const customers = useRemoteData(loadCustomers);
  const config = useRemoteData(loadConfig);
  const hasFailed = customers.error || config.error;

  function retry() {
    customers.reload();
    config.reload();
  }

  return (
    <main className="mx-auto w-full max-w-md px-4 py-8">
      <ThemeToggle className="mb-4 ml-auto flex w-fit [&_button]:size-11" />
      <h1 className="font-heading text-xl font-semibold">Nova Bank softphone</h1>
      <p className="mt-1 mb-6 text-sm text-muted-foreground">
        Pick whose phone this is. When a reminder run dials them, it rings here.
      </p>
      {customers.data && config.data ? <Softphone customers={customers.data} config={config.data} /> : null}
      {!(customers.data && config.data) && !hasFailed ? <Skeleton className="h-11 w-full" /> : null}
      {hasFailed ? <LoadFailed onRetry={retry} /> : null}
    </main>
  );
}
