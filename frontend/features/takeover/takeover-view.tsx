"use client";

import { Keyboard, Mic, OctagonX, PhoneOff, TriangleAlert } from "lucide-react";
import { useEffect, useRef, type RefObject } from "react";
import { StatusBadge } from "@/components/status-badge";
import { Transcript } from "@/components/transcript";
import { Button } from "@/components/ui/button";
import { FakeUtteranceForm } from "@/features/demo-call/fake-utterance-form";
import { useNow } from "@/features/calls/use-now";
import { formatDuration } from "@/lib/format";
import type { TakeoverController } from "./use-takeover";
import type { ActiveTakeover } from "./takeover-state";
import { UndoToast } from "./undo-toast";
import { useCallTranscript } from "./use-call-transcript";

const RECORDING_REMINDER = "This call is recorded. Tell the caller.";
const CALLER_DISCONNECTED = "Caller disconnected";
const SUPERVISOR_FAKE_LABEL = "Say as the supervisor (test mode, no microphone)";

function useFocusOnChange(headingRef: RefObject<HTMLHeadingElement | null>, shouldFocus: boolean, stage: ActiveTakeover["stage"]) {
  useEffect(() => {
    if (shouldFocus) headingRef.current?.focus();
  }, [headingRef, shouldFocus, stage]);
}

type TakeoverHeadingProps = { active: ActiveTakeover; nowMs: number; headingRef: RefObject<HTMLHeadingElement | null> };

function TakeoverHeading({ active, nowMs, headingRef }: TakeoverHeadingProps) {
  const hasEnded = active.stage === "ended";
  useFocusOnChange(headingRef, active.stage === "live" || hasEnded, active.stage);
  return (
    <header className="flex flex-col gap-2">
      <h2 ref={headingRef} tabIndex={-1} className="font-heading text-lg font-semibold outline-offset-4">
        {hasEnded ? `Call ended with ${active.customerName}` : `Live call with ${active.customerName}`}
      </h2>
      {hasEnded ? (
        <StatusBadge status="Completed" />
      ) : (
        <StatusBadge status="LIVE" elapsed={formatDuration(nowMs - active.startedAtMs)} />
      )}
    </header>
  );
}

function RecordingReminder() {
  return (
    <p className="flex items-center gap-2 rounded-md border border-warning/25 bg-warning-tint px-3 py-2 text-base font-medium text-warning">
      <TriangleAlert className="size-4 shrink-0" aria-hidden />
      {RECORDING_REMINDER}
    </p>
  );
}

function CallerDisconnectedBanner() {
  return (
    <p className="flex items-center gap-2 rounded-md border border-danger/25 bg-danger-tint px-3 py-2 text-base font-medium text-danger">
      <OctagonX className="size-4 shrink-0" aria-hidden />
      {CALLER_DISCONNECTED}
    </p>
  );
}

function ConnectionLostBanner() {
  return (
    <p className="flex items-center gap-2 rounded-md border border-danger/25 bg-danger-tint px-3 py-2 text-base font-medium text-danger">
      <OctagonX className="size-4 shrink-0" aria-hidden />
      The audio connection was lost, so the call ended.
    </p>
  );
}

function AudioStatus({ active }: { active: ActiveTakeover }) {
  const { usesMicrophone, stage } = active;
  if (stage === "connecting") return <p className="text-sm text-muted-foreground">Connecting call audio…</p>;
  const Icon = usesMicrophone ? Mic : Keyboard;
  const text = usesMicrophone
    ? "Microphone live. You can hear the caller and they can hear you."
    : "Test mode: no microphone. Type what you want to say below.";
  return (
    <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
      <Icon className="size-3.5" aria-hidden />
      {text}
    </p>
  );
}

function LiveTranscript({ callId, refreshToken }: { callId: string; refreshToken: number }) {
  const lines = useCallTranscript(callId, refreshToken);
  return (
    <div className="rounded-lg border border-border bg-surface p-3">
      <h3 className="mb-3 text-md font-semibold">Live transcript</h3>
      {lines.length === 0 ? (
        <p className="text-sm text-muted-foreground">The conversation appears here as it happens.</p>
      ) : (
        <Transcript lines={lines} followLive className="max-h-96 min-h-48" />
      )}
    </div>
  );
}

function EndedNotice({ active }: { active: ActiveTakeover }) {
  if (active.endReason === "caller_disconnected") return <CallerDisconnectedBanner />;
  if (active.endReason === "connection_lost") return <ConnectionLostBanner />;
  return <p className="text-sm text-muted-foreground">The call is complete and the escalation is resolved.</p>;
}

type TakeoverViewProps = { takeover: TakeoverController; onDismiss: () => void };

export function TakeoverView({ takeover, onDismiss }: TakeoverViewProps) {
  const active = takeover.state.active;
  const nowMs = useNow(active?.stage !== "ended");
  const headingRef = useRef<HTMLHeadingElement>(null);
  if (!active) return null;
  const isLive = active.stage === "live";
  return (
    <section aria-label="Live takeover" className="mx-auto flex max-w-[720px] flex-col gap-4 p-4">
      <TakeoverHeading active={active} nowMs={nowMs} headingRef={headingRef} />
      {isLive ? (
        <UndoToast
          customerName={active.customerName}
          deadlineMs={active.undoDeadlineMs}
          nowMs={nowMs}
          onUndo={takeover.undo}
          onFocusLost={() => headingRef.current?.focus()}
        />
      ) : null}
      {active.recordingReminder ? <RecordingReminder /> : null}
      {active.stage === "ended" ? <EndedNotice active={active} /> : <AudioStatus active={active} />}
      <LiveTranscript callId={active.callId} refreshToken={takeover.transcriptVersion} />
      {isLive && !active.usesMicrophone ? (
        <FakeUtteranceForm onSend={takeover.sendFakeUtterance} label={SUPERVISOR_FAKE_LABEL} />
      ) : null}
      {active.actionError ? (
        <p role="alert" className="flex items-center gap-1.5 text-sm text-danger">
          <OctagonX className="size-3.5" aria-hidden />
          {active.actionError}
        </p>
      ) : null}
      <div>
        {active.stage === "ended" ? (
          <Button onClick={onDismiss}>Back to escalations</Button>
        ) : (
          <Button variant="destructive" disabled={!isLive || active.isEnding} onClick={takeover.endCall}>
            <PhoneOff aria-hidden />
            End call
          </Button>
        )}
      </div>
    </section>
  );
}
