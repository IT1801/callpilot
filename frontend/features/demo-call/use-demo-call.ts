"use client";

import { useCallback } from "react";
import { apiPost } from "@/lib/api";
import { getCallSocketBaseUrl } from "@/lib/config";
import { useCallSocket, type CallSocket } from "@/features/call/use-call-socket";

type Ticket = { ticket: string };

export type DemoCall = Omit<CallSocket, "connect"> & {
  start: (customerId: string) => Promise<void>;
};

export function useDemoCall({ usesMicrophone }: { usesMicrophone: boolean }): DemoCall {
  const { connect, ...socket } = useCallSocket({ usesMicrophone });

  const start = useCallback(
    (customerId: string) =>
      connect(async () => {
        const { ticket } = await apiPost<Ticket>("/demo/tickets", { customerId });
        return `${getCallSocketBaseUrl()}/ws/demo-call?ticket=${encodeURIComponent(ticket)}`;
      }),
    [connect],
  );

  return { ...socket, start };
}
