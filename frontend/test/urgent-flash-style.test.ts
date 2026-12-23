import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(join(__dirname, "../app/globals.css"), "utf8");

describe("urgent flash styling", () => {
  it("runs the flash animation for 2 seconds", () => {
    expect(css).toMatch(/--animate-urgent-flash:\s*urgent-flash\s+2s\b/);
  });

  it("starts the flash from the urgent flash tint", () => {
    expect(css).toMatch(/@keyframes urgent-flash\s*{\s*from\s*{\s*background-color:\s*var\(--color-urgent-flash\)/);
  });

  it("turns the flash animation off under reduced motion", () => {
    const reducedMotion = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reducedMotion).toMatch(/\.animate-urgent-flash\s*{\s*animation:\s*none/);
  });
});
