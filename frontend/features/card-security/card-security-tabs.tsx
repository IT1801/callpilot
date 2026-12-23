"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";
import { CardBlocksTable } from "./card-blocks-table";
import { FailedAttemptsTable } from "./failed-attempts-table";

const TABS = [
  { id: "blocks", label: "Card blocks", Panel: CardBlocksTable },
  { id: "failed", label: "Failed verification attempts", Panel: FailedAttemptsTable },
] as const;

type TabId = (typeof TABS)[number]["id"];

const tabElementId = (id: TabId) => `card-security-tab-${id}`;
const panelElementId = (id: TabId) => `card-security-panel-${id}`;

function neighbourIndex(key: string, current: number): number | null {
  if (key === "ArrowRight") return (current + 1) % TABS.length;
  if (key === "ArrowLeft") return (current - 1 + TABS.length) % TABS.length;
  if (key === "Home") return 0;
  if (key === "End") return TABS.length - 1;
  return null;
}

export function CardSecurityTabs() {
  const [activeId, setActiveId] = useState<TabId>("blocks");
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const ActivePanel = TABS.find((tab) => tab.id === activeId)!.Panel;

  function moveFocus(event: KeyboardEvent, index: number) {
    const target = neighbourIndex(event.key, index);
    if (target === null) return;
    event.preventDefault();
    setActiveId(TABS[target].id);
    tabRefs.current[TABS[target].id]?.focus();
  }

  return (
    <section aria-labelledby="card-security-heading">
      <h1 id="card-security-heading" className="mb-4 font-heading text-xl font-semibold">
        Card security
      </h1>
      <div role="tablist" aria-label="Card security" className="mb-3 flex gap-1 border-b border-border">
        {TABS.map(({ id, label }, index) => {
          const isActive = id === activeId;
          return (
            <button
              key={id}
              ref={(element) => {
                tabRefs.current[id] = element;
              }}
              type="button"
              role="tab"
              id={tabElementId(id)}
              aria-selected={isActive}
              aria-controls={panelElementId(id)}
              tabIndex={isActive ? 0 : -1}
              onClick={() => setActiveId(id)}
              onKeyDown={(event) => moveFocus(event, index)}
              className={cn(
                "-mb-px min-h-11 cursor-pointer border-b-2 border-transparent px-3 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                isActive && "border-primary text-foreground",
              )}
            >
              {label}
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id={panelElementId(activeId)}
        aria-labelledby={tabElementId(activeId)}
        className="overflow-hidden rounded-lg border border-border bg-surface"
      >
        <ActivePanel />
      </div>
    </section>
  );
}
