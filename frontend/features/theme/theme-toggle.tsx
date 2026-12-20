"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import type { ComponentType } from "react";
import { cn } from "@/lib/utils";
import type { ThemePreference } from "./theme";
import { useTheme } from "./use-theme";

type Option = { value: ThemePreference; label: string; Icon: ComponentType<{ "aria-hidden": boolean }> };

const OPTIONS: Option[] = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
];

export function ThemeToggle({ className }: { className?: string }) {
  const { preference, setPreference } = useTheme();
  return (
    <div role="group" aria-label="Colour theme" className={cn("inline-flex rounded-md border border-input bg-surface p-0.5", className)}>
      {OPTIONS.map(({ value, label, Icon }) => (
        <button
          key={value}
          type="button"
          aria-label={label}
          title={label}
          aria-pressed={preference === value}
          onClick={() => setPreference(value)}
          className="inline-flex size-7 cursor-pointer items-center justify-center rounded-sm text-muted-foreground transition-colors hover:bg-surface-2 aria-pressed:bg-primary aria-pressed:text-primary-foreground [&_svg]:size-4"
        >
          <Icon aria-hidden />
        </button>
      ))}
    </div>
  );
}
