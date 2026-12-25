export const SESSION_COOKIE = "callpilot_session";
export const SIGN_IN_PATH = "/sign-in";

const PUBLIC_PATH_PREFIXES = [SIGN_IN_PATH, "/demo-call", "/softphone"];

function isPublicPath(pathname: string): boolean {
  return PUBLIC_PATH_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function shouldRedirectToSignIn(pathname: string, hasSessionCookie: boolean): boolean {
  return !hasSessionCookie && !isPublicPath(pathname);
}
