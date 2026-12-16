"use client";

import { Inbox, LogOut, PhoneCall } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ComponentType, ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiGet, apiPost } from "@/lib/api";
import type { CurrentUser } from "@/lib/api-schemas";
import { useRemoteData } from "@/lib/use-remote-data";
import { cn } from "@/lib/utils";

const NAV_ITEMS: { href: string; label: string; Icon: ComponentType<{ className: string; "aria-hidden": boolean }> }[] = [
  { href: "/calls", label: "Calls", Icon: PhoneCall },
  { href: "/escalations", label: "Escalations", Icon: Inbox },
];

const loadCurrentUser = () => apiGet<CurrentUser>("/auth/me");

function UserMenu() {
  const router = useRouter();
  const { data: user } = useRemoteData(loadCurrentUser);

  async function signOut() {
    await apiPost("/auth/sign-out");
    router.replace("/sign-in");
  }

  return (
    <div className="flex items-center gap-3">
      {user ? <span className="text-sm">{user.name}</span> : <Skeleton className="h-4 w-24" />}
      <Button variant="ghost" onClick={signOut}>
        <LogOut aria-hidden />
        Sign out
      </Button>
    </div>
  );
}

function NavItems() {
  const pathname = usePathname();
  return (
    <ul className="flex flex-col gap-1">
      {NAV_ITEMS.map(({ href, label, Icon }) => {
        const isActive = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <li key={href}>
            <Link
              href={href}
              aria-current={isActive ? "page" : undefined}
              className={cn(
                "flex h-8 items-center gap-2 rounded-md px-2 text-sm font-medium hover:bg-surface-2",
                isActive && "bg-surface-3",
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

export function DashboardShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:z-10 focus:bg-surface focus:p-2"
      >
        Skip to main content
      </a>
      <nav aria-label="Primary" className="hidden w-56 shrink-0 border-r border-border bg-surface p-3 md:block">
        <p className="mb-4 px-2 font-heading text-md font-semibold">CallPilot</p>
        <NavItems />
      </nav>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center justify-between border-b border-border bg-surface px-4">
          <Link href="/calls" className="font-heading font-semibold md:invisible">
            CallPilot
          </Link>
          <UserMenu />
        </header>
        <main id="main" className="mx-auto w-full max-w-[1600px] flex-1 p-4 md:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
