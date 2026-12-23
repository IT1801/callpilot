"use client";

import { Bot, ChevronsDown, Headset, User } from "lucide-react";
import { useEffect, useRef, useState, type ComponentType } from "react";
import { CardBlockedActionCard } from "@/components/card-blocked-action";
import { Button } from "@/components/ui/button";
import type { Speaker, TurnAction } from "@/lib/api-schemas";
import { formatDuration } from "@/lib/format";
import { cn } from "@/lib/utils";

export type TranscriptLine = { speaker: Speaker; text: string; offsetMs?: number; action?: TurnAction | null };

const SPEAKER_STYLES: Record<
  Speaker,
  { label: string; Icon: ComponentType<{ className?: string; "aria-hidden": boolean }>; bubble: string; isRight: boolean }
> = {
  customer: { label: "Customer", Icon: User, bubble: "bg-surface-2 rounded-tl-xs", isRight: false },
  ai: { label: "CallPilot AI", Icon: Bot, bubble: "border border-border bg-surface rounded-tl-xs", isRight: false },
  supervisor: {
    label: "Supervisor",
    Icon: Headset,
    bubble: "border border-accent bg-primary-tint rounded-tr-xs",
    isRight: true,
  },
};

const STICK_THRESHOLD_PX = 24;

function Bubble({ line }: { line: TranscriptLine }) {
  const { label, Icon, bubble, isRight } = SPEAKER_STYLES[line.speaker];
  return (
    <li className={cn("flex", isRight ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[80%] rounded-lg px-3 py-2", bubble)}>
        <p className="flex items-center gap-1.5 text-xs">
          <Icon className="size-3.5" aria-hidden />
          <span className="font-medium">{label}</span>
          {line.offsetMs === undefined ? null : (
            <span className="font-mono text-muted-foreground">{formatDuration(line.offsetMs)}</span>
          )}
        </p>
        <p className="mt-1 text-base break-words whitespace-pre-wrap">{line.text}</p>
        {line.action ? <CardBlockedActionCard action={line.action} /> : null}
      </div>
    </li>
  );
}

function isNearBottom(element: HTMLElement): boolean {
  return element.scrollHeight - element.scrollTop - element.clientHeight < STICK_THRESHOLD_PX;
}

export function Transcript({
  lines,
  followLive = false,
  className,
}: {
  lines: TranscriptLine[];
  followLive?: boolean;
  className?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [isAwayFromBottom, setIsAwayFromBottom] = useState(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!followLive || !container || isAwayFromBottom) return;
    container.scrollTop = container.scrollHeight;
  }, [lines, followLive, isAwayFromBottom]);

  function jumpToLive() {
    const container = containerRef.current;
    if (container) container.scrollTop = container.scrollHeight;
    setIsAwayFromBottom(false);
  }

  return (
    <div className="relative">
      <div
        ref={containerRef}
        role="log"
        aria-live="off"
        aria-label="Call transcript"
        tabIndex={0}
        onScroll={(event) => followLive && setIsAwayFromBottom(!isNearBottom(event.currentTarget))}
        className={cn("overflow-y-auto", className)}
      >
        <ul className="flex flex-col gap-2">
          {lines.map((line, index) => (
            <Bubble key={index} line={line} />
          ))}
        </ul>
      </div>
      {followLive && isAwayFromBottom ? (
        <Button variant="outline" onClick={jumpToLive} className="absolute right-3 bottom-3 shadow-[var(--shadow-pop)]">
          <ChevronsDown aria-hidden />
          Jump to live
        </Button>
      ) : null}
    </div>
  );
}
