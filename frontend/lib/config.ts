const DEFAULT_BACKEND_PORT = 8000;

export function getCallSocketBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_CALL_SOCKET_URL;
  if (configured) return configured;
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.hostname}:${DEFAULT_BACKEND_PORT}`;
}
