import { describe, expect, it } from "vitest";
import { SESSION_COOKIE, SIGN_IN_PATH, shouldRedirectToSignIn } from "./session-guard";

describe("shouldRedirectToSignIn", () => {
  it.each(["/calls", "/calls/abc123", "/escalations", "/campaigns", "/campaigns/new", "/campaigns/abc123", "/"])(
    "sends a visitor without a session cookie from %s to sign-in",
    (path) => {
      expect(shouldRedirectToSignIn(path, false)).toBe(true);
    },
  );

  it.each(["/calls", "/calls/abc123", "/"])(
    "lets a visitor with a session cookie open %s",
    (path) => {
      expect(shouldRedirectToSignIn(path, true)).toBe(false);
    },
  );

  it("lets anyone open the sign-in page", () => {
    expect(shouldRedirectToSignIn(SIGN_IN_PATH, false)).toBe(false);
  });

  it("lets customers open the demo call page without signing in", () => {
    expect(shouldRedirectToSignIn("/demo-call", false)).toBe(false);
  });

  it("lets a borrower open the softphone page without signing in", () => {
    expect(shouldRedirectToSignIn("/softphone", false)).toBe(false);
  });

  it("does not treat a look-alike of the softphone path as public", () => {
    expect(shouldRedirectToSignIn("/softphones", false)).toBe(true);
    expect(shouldRedirectToSignIn("/campaigns/softphone", false)).toBe(true);
  });

  it("does not treat look-alike paths as public", () => {
    expect(shouldRedirectToSignIn("/demo-calls", false)).toBe(true);
    expect(shouldRedirectToSignIn("/sign-in-help", false)).toBe(true);
    expect(shouldRedirectToSignIn("/calls/demo-call", false)).toBe(true);
  });

  it("names the cookie the backend sets", () => {
    expect(SESSION_COOKIE).toBe("callpilot_session");
  });
});
