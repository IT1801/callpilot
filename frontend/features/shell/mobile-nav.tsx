"use client";

import { Menu, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { NavItems } from "./nav-items";

const PANEL_ID = "mobile-nav-panel";

export function MobileNav() {
  const [isOpen, setIsOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (isOpen) panelRef.current?.querySelector("a")?.focus();
  }, [isOpen]);

  function closeAndRestoreFocus() {
    setIsOpen(false);
    buttonRef.current?.focus();
  }

  function closeOnEscape(event: React.KeyboardEvent) {
    if (event.key === "Escape" && isOpen) closeAndRestoreFocus();
  }

  return (
    <div className="md:hidden" onKeyDown={closeOnEscape}>
      <Button
        ref={buttonRef}
        variant="ghost"
        size="icon"
        className="size-11"
        aria-expanded={isOpen}
        aria-controls={PANEL_ID}
        aria-label={isOpen ? "Close menu" : "Open menu"}
        onClick={() => setIsOpen((wasOpen) => !wasOpen)}
      >
        {isOpen ? <X aria-hidden /> : <Menu aria-hidden />}
      </Button>
      <nav
        ref={panelRef}
        id={PANEL_ID}
        aria-label="Primary"
        hidden={!isOpen}
        className="absolute inset-x-0 top-12 z-20 border-b border-border bg-surface p-3"
      >
        <NavItems linkClassName="h-11" onNavigate={() => setIsOpen(false)} />
      </nav>
    </div>
  );
}
