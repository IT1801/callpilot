import { act } from "@testing-library/react";
import { vi } from "vitest";

type Listener = (message: MessageEvent<string>) => void;

export class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  isClosed = false;
  private listeners = new Map<string, Listener>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: Listener) {
    this.listeners.set(type, listener);
  }

  close() {
    this.isClosed = true;
  }

  open() {
    act(() => this.onopen?.());
  }

  fail() {
    act(() => this.onerror?.());
  }

  emit(type: string, payload: object = {}) {
    act(() => this.listeners.get(type)?.({ data: JSON.stringify(payload) } as MessageEvent<string>));
  }
}

export function installFakeEventSource() {
  FakeEventSource.instances = [];
  vi.stubGlobal("EventSource", FakeEventSource);
}

export const openStreams = () => FakeEventSource.instances.filter((source) => !source.isClosed);
