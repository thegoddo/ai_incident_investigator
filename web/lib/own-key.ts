"use client";

import { useSyncExternalStore } from "react";
import type { ModelChoice } from "@/lib/api";

/** A visitor's own key in the public demo. It lives in this browser tab and nowhere else. */
export type OwnKey = {
  provider: NonNullable<ModelChoice["provider"]>;
  model: string | null;
  api_key: string;
};

const NAME = "own-model-key";
const CHANGED = "own-model-key-changed";

function read() {
  try {
    return sessionStorage.getItem(NAME);
  } catch {
    return null; // Storage can be blocked.
  }
}

function parse(saved: string | null): OwnKey | null {
  return saved ? (JSON.parse(saved) as OwnKey) : null;
}

export function keepOwnKey(key: OwnKey | null) {
  if (key) sessionStorage.setItem(NAME, JSON.stringify(key));
  else sessionStorage.removeItem(NAME);
  window.dispatchEvent(new Event(CHANGED));
}

/** Sent with an upload or a question, so the API can use the key for that one investigation. */
export function ownKeyHeaders(): Record<string, string> {
  const key = parse(read());
  return key ? { "x-model-provider": key.provider, "x-model-key": key.api_key } : {};
}

function subscribe(changed: () => void) {
  window.addEventListener(CHANGED, changed);
  return () => window.removeEventListener(CHANGED, changed);
}

export function useOwnKey(): OwnKey | null {
  return parse(useSyncExternalStore(subscribe, read, () => null));
}
