export type Received<T> = { payload: T; receivedAtMs: number };

export async function receiveNow<T>(request: Promise<T>): Promise<Received<T>> {
  const payload = await request;
  return { payload, receivedAtMs: Date.now() };
}

export function liveWaitSeconds(serverWaitSeconds: number, receivedAtMs: number, nowMs: number): number {
  const secondsSinceReceipt = Math.max(0, Math.floor((nowMs - receivedAtMs) / 1000));
  return serverWaitSeconds + secondsSinceReceipt;
}
