import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "app/globals.css"), "utf8");

type Tokens = Record<string, string>;
type Rgb = [number, number, number];

function declarationsIn(selector: string): Tokens {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("\n}", start));
  const tokens: Tokens = {};
  for (const [, name, value] of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) tokens[name] = value.trim();
  return tokens;
}

function themeTokens(overrides: Tokens): Tokens {
  return { ...declarationsIn(":root"), ...overrides };
}

const THEMES = {
  light: themeTokens({}),
  dark: themeTokens(declarationsIn(".dark")),
};

function hexToRgb(hex: string): Rgb {
  const digits = hex.replace("#", "");
  return [0, 2, 4].map((offset) => parseInt(digits.slice(offset, offset + 2), 16) / 255) as Rgb;
}

const toLinear = (channel: number) => (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
const toSrgb = (channel: number) => (channel <= 0.0031308 ? channel * 12.92 : 1.055 * channel ** (1 / 2.4) - 0.055);

function luminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map(toLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(foreground: Rgb, background: Rgb): number {
  const [lighter, darker] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (lighter + 0.05) / (darker + 0.05);
}

function toOklab(rgb: Rgb): Rgb {
  const [r, g, b] = rgb.map(toLinear);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

function fromOklab([lightness, a, b]: Rgb): Rgb {
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
  return linear.map((channel) => toSrgb(Math.min(1, Math.max(0, channel)))) as Rgb;
}

// Mirrors `color-mix(in oklab, var(--x) <percent>%, var(--surface))` used for the *-tint tokens.
function tintOver(tokens: Tokens, colourToken: string, percent: number): Rgb {
  const colour = toOklab(hexToRgb(tokens[colourToken]));
  const surface = toOklab(hexToRgb(tokens["--surface"]));
  const weight = percent / 100;
  return fromOklab(colour.map((channel, index) => channel * weight + surface[index] * (1 - weight)) as Rgb);
}

const colour = (tokens: Tokens, name: string) => hexToRgb(tokens[name]);

const TEXT_MINIMUM = 4.5;
const UI_MINIMUM = 3;
const URGENT_FLASH_PERCENT = 16;

const TINTED_BADGES = [
  ["--status-live", 10],
  ["--status-success", 10],
  ["--status-warning", 10],
  ["--status-danger", 10],
  ["--status-urgent", 10],
  ["--tier-t0", 10],
  ["--tier-t1", 10],
  ["--primary", 8],
] as const;

describe.each(Object.entries(THEMES))("%s theme colour contrast", (_theme, tokens) => {
  it.each(TINTED_BADGES)("keeps %s text readable on its own tint", (token, percent) => {
    expect(contrastRatio(colour(tokens, token), tintOver(tokens, token, percent))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it.each(["--status-live", "--status-success", "--status-warning", "--status-danger", "--status-urgent", "--tier-t0", "--tier-t1", "--tier-t2"])(
    "keeps %s text readable on the page and card surfaces",
    (token) => {
      expect(contrastRatio(colour(tokens, token), colour(tokens, "--background"))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
      expect(contrastRatio(colour(tokens, token), colour(tokens, "--surface"))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
    },
  );

  it.each(["--background", "--surface", "--surface-2"])("keeps body text readable on %s", (surface) => {
    expect(contrastRatio(colour(tokens, "--foreground"), colour(tokens, surface))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it.each(["--background", "--surface", "--surface-2"])("keeps muted text readable on %s", (surface) => {
    expect(contrastRatio(colour(tokens, "--muted-foreground"), colour(tokens, surface))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it.each(["--foreground", "--muted-foreground"])("keeps %s readable on the urgent flash tint", (token) => {
    expect(contrastRatio(colour(tokens, token), tintOver(tokens, "--status-urgent", URGENT_FLASH_PERCENT))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it("keeps muted text readable on the selected-card surface", () => {
    expect(contrastRatio(colour(tokens, "--muted-foreground"), colour(tokens, "--surface-3"))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it("keeps primary button text readable", () => {
    expect(contrastRatio(colour(tokens, "--primary-foreground"), colour(tokens, "--primary"))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it("keeps accent button text readable", () => {
    expect(contrastRatio(colour(tokens, "--accent-foreground"), colour(tokens, "--accent"))).toBeGreaterThanOrEqual(TEXT_MINIMUM);
  });

  it.each(["--background", "--surface"])("makes the focus ring visible against %s", (surface) => {
    expect(contrastRatio(colour(tokens, "--ring"), colour(tokens, surface))).toBeGreaterThanOrEqual(UI_MINIMUM);
  });

  it.each(["--background", "--surface"])("makes the input border visible against %s", (surface) => {
    expect(contrastRatio(colour(tokens, "--input"), colour(tokens, surface))).toBeGreaterThanOrEqual(UI_MINIMUM);
  });
});

describe("contrast calculation", () => {
  it("rates black on white as 21:1", () => {
    expect(contrastRatio([0, 0, 0], [1, 1, 1])).toBeCloseTo(21, 5);
  });

  it("reads both themes' custom properties from the stylesheet", () => {
    expect(THEMES.light["--background"]).toBe("#faf8f5");
    expect(THEMES.dark["--background"]).toBe("#12110f");
    expect(THEMES.dark["--input"]).not.toBe(THEMES.light["--input"]);
  });

  it("mixes none of the colour in at 0%, leaving the surface", () => {
    const mixed = tintOver(THEMES.light, "--status-danger", 0);

    expect(mixed.map((channel) => Math.round(channel * 255))).toEqual([255, 255, 255]);
  });

  it("mixes all of the colour in at 100%", () => {
    const mixed = tintOver(THEMES.light, "--status-danger", 100);

    expect(mixed.map((channel) => Math.round(channel * 255))).toEqual([0xb9, 0x1c, 0x1c]);
  });
});
