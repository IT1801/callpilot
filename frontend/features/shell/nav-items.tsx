"use client";

import { Inbox, Megaphone, PhoneCall, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ComponentType } from "react";
import { cn } from "@/lib/utils";

const NAV_ITEMS: { href: string; label: string; Icon: ComponentType<{ className: string; "aria-hidden": boolean }> }[] = [
  { href: "/calls", label: "Calls", Icon: PhoneCall },
  { href: "/escalations", label: "Escalations", Icon: Inbox },
  { href: "/campaigns", label: "Campaigns", Icon: Megaphone },
  { href: "/card-security", label: "Card security", Icon: ShieldAlert },
];

type NavItemsProps = { linkClassName?: string; onNavigate?: () => void };

export function NavItems({ linkClassName, onNavigate }: NavItemsProps) {
  const pathname = usePathname();
  return (
    <ul className="flex flex-col gap-1">
      {NAV_ITEMS.map(({ href, label, Icon }) => {
        const isActive = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <li key={href}>
            <Link
              href={href}
              onClick={onNavigate}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex h-8 items-center gap-2 rounded-md px-2 text-sm font-medium hover:bg-surface-2",
                isActive && "bg-surface-3",
                linkClassName,
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
