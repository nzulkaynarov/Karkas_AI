import { ApiError } from "@/lib/api";
import type { IssueLocation } from "@/types/api";

/**
 * Offline outbox for new issues: when the site has no signal, the issue (with photos)
 * is kept in IndexedDB on the device and sent once the network is back. Each item carries
 * a device-generated client_id, so a retry after a lost response never creates a duplicate.
 */

export interface OutboxIssue {
  clientId: string;
  title: string;
  description: string;
  ball?: string;
  location?: Partial<IssueLocation>;
  files: File[];
  blocksWork?: boolean;
  createdAt: string;
  /** Set when the server rejected the item (it stays visible, it is not retried). */
  error?: string;
}

export interface OutboxStore {
  all(): Promise<OutboxIssue[]>;
  put(item: OutboxIssue): Promise<void>;
  remove(clientId: string): Promise<void>;
}

export const OUTBOX_CHANGED_EVENT = "karkas:outbox-changed";

const DB_NAME = "karkas-outbox";
const STORE = "issues";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "clientId" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function run<T>(mode: IDBTransactionMode, fn: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return openDb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = fn(tx.objectStore(STORE));
        tx.oncomplete = () => {
          db.close();
          resolve(req.result);
        };
        tx.onerror = () => {
          db.close();
          reject(tx.error);
        };
      }),
  );
}

export const idbOutboxStore: OutboxStore = {
  all: () => run("readonly", (s) => s.getAll() as IDBRequest<OutboxIssue[]>),
  put: async (item) => {
    await run("readwrite", (s) => s.put(item));
  },
  remove: async (clientId) => {
    await run("readwrite", (s) => s.delete(clientId));
  },
};

export function outboxAvailable(): boolean {
  return typeof indexedDB !== "undefined";
}

export function newClientId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `c-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/** A failure that means "no connection" (fetch threw), not "the server said no". */
export function isNetworkError(err: unknown): boolean {
  if (err instanceof ApiError) return false;
  return err instanceof TypeError || (typeof navigator !== "undefined" && navigator.onLine === false);
}

function notify() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(OUTBOX_CHANGED_EVENT));
}

export async function queueIssue(item: OutboxIssue, store: OutboxStore = idbOutboxStore): Promise<void> {
  await store.put(item);
  notify();
}

export async function discardIssue(clientId: string, store: OutboxStore = idbOutboxStore): Promise<void> {
  await store.remove(clientId);
  notify();
}

export interface FlushResult {
  sent: number;
  remaining: number;
}

/**
 * Send queued issues oldest first. Stops at the first network error (still offline) or
 * 401 (login needed). Any other server refusal is kept with its message, not retried.
 */
export async function flushOutbox(
  send: (item: OutboxIssue) => Promise<unknown>,
  store: OutboxStore = idbOutboxStore,
): Promise<FlushResult> {
  const items = (await store.all()).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  let sent = 0;
  for (const item of items) {
    if (item.error) continue;
    try {
      await send(item);
      await store.remove(item.clientId);
      sent += 1;
    } catch (err) {
      if (isNetworkError(err) || (err instanceof ApiError && (err.status === 401 || err.status >= 500))) {
        break;
      }
      await store.put({ ...item, error: err instanceof Error ? err.message : String(err) });
    }
  }
  const remaining = (await store.all()).length;
  if (sent > 0 || remaining !== items.length) notify();
  return { sent, remaining };
}
