import type { ReactNode } from "react";
import { DashboardShell } from "@/features/shell/dashboard-shell";

export default function DashboardLayout({ children }: { children: ReactNode }) {
  return <DashboardShell>{children}</DashboardShell>;
}
