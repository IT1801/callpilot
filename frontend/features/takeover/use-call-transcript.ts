"use client";

import { useCallback } from "react";
import type { TranscriptLine } from "@/components/transcript";
import { apiGet } from "@/lib/api";
import type { CallDetail } from "@/lib/api-schemas";
import { useReloadOnChange } from "@/lib/use-reload-on-change";
import { useRemoteData } from "@/lib/use-remote-data";

export function useCallTranscript(callId: string, refreshToken: number): TranscriptLine[] {
  const loadCall = useCallback(() => apiGet<CallDetail>(`/calls/${callId}`), [callId]);
  const { data: call, reload } = useRemoteData(loadCall);
  useReloadOnChange(refreshToken, reload);
  return call?.turns ?? [];
}
