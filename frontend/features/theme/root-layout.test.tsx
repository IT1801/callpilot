import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { THEME_INIT_SCRIPT } from "./theme-script";

vi.mock("next/font/google", () => {
  const font = () => ({ variable: "font-var" });
  return { Fraunces: font, IBM_Plex_Sans: font, IBM_Plex_Mono: font };
});

describe("root layout", () => {
  it("runs the theme init script in the head so the first paint has the right theme", async () => {
    const { default: RootLayout } = await import("./../../app/layout");

    const markup = renderToStaticMarkup(RootLayout({ children: <p>page</p> } as Parameters<typeof RootLayout>[0]));

    const head = markup.slice(markup.indexOf("<head>"), markup.indexOf("</head>"));
    expect(head).toContain(THEME_INIT_SCRIPT);
    expect(markup.indexOf("<head>")).toBeLessThan(markup.indexOf("<p>page</p>"));
  });
});
