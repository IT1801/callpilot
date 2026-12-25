import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(join(__dirname, "../app/globals.css"), "utf8");
const reducedMotion = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));

describe("incoming call ring styling", () => {
  it("pulses the ring with an animation", () => {
    expect(css).toMatch(/--animate-live-ring:\s*live-ring\b/);
  });

  it("holds the ring still under reduced motion", () => {
    expect(reducedMotion).toMatch(/\.live-ring\s*{[^}]*animation:\s*none/);
    expect(reducedMotion).toMatch(/\.live-ring\s*{[^}]*transform:\s*none/);
  });

  it("outlines the still ring, so it is still visible without the pulse", () => {
    expect(reducedMotion).toMatch(/\.live-ring\s*{[^}]*outline:\s*2px solid/);
  });
});
