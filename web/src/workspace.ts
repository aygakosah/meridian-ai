// Which data the page shows. The service keeps the two in separate databases, and every request
// says which one it means. Remembered for this tab only.
import { useSyncExternalStore } from "react";
import type { Workspace } from "./types";

const KEY = "workspace";
const listeners = new Set<() => void>();
let now: Workspace = globalThis.sessionStorage?.getItem(KEY) === "trial" ? "trial" : "demo";

export const workspace = () => now;

export function show(next: Workspace) {
  now = next;
  sessionStorage.setItem(KEY, next);
  for (const tell of listeners) tell();
}

export const useWorkspace = () =>
  useSyncExternalStore((tell) => {
    listeners.add(tell);
    return () => listeners.delete(tell);
  }, workspace);
