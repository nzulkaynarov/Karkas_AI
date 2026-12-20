import { describe, expect, it } from "vitest";

import { ApiError } from "@/lib/api";
import { type OutboxIssue, type OutboxStore, flushOutbox, isNetworkError } from "@/lib/outbox";

function memoryStore(initial: OutboxIssue[]): OutboxStore & { items: Map<string, OutboxIssue> } {
  const items = new Map(initial.map((i) => [i.clientId, i]));
  return {
    items,
    all: async () => [...items.values()],
    put: async (item) => {
      items.set(item.clientId, item);
    },
    remove: async (id) => {
      items.delete(id);
    },
  };
}

const item = (clientId: string, createdAt: string): OutboxIssue => ({
  clientId,
  title: `Замечание ${clientId}`,
  description: "",
  files: [],
  createdAt,
});

describe("offline outbox", () => {
  it("sends queued issues oldest first and empties the queue", async () => {
    const store = memoryStore([item("b", "2026-12-20T10:00:02Z"), item("a", "2026-12-20T10:00:01Z")]);
    const sent: string[] = [];
    const result = await flushOutbox(async (i) => sent.push(i.clientId), store);
    expect(sent).toEqual(["a", "b"]);
    expect(result).toEqual({ sent: 2, remaining: 0 });
  });

  it("keeps everything when the network is still down", async () => {
    const store = memoryStore([item("a", "1"), item("b", "2")]);
    const result = await flushOutbox(async () => {
      throw new TypeError("Failed to fetch");
    }, store);
    expect(result).toEqual({ sent: 0, remaining: 2 });
    expect([...store.items.values()].every((i) => !i.error)).toBe(true);
  });

  it("stops on 401 without marking items, so they go after login", async () => {
    const store = memoryStore([item("a", "1")]);
    await flushOutbox(async () => {
      throw new ApiError("Нужен вход", 401);
    }, store);
    expect(store.items.get("a")?.error).toBeUndefined();
  });

  it("keeps a refused item with its reason and does not retry it", async () => {
    const store = memoryStore([item("a", "1"), item("b", "2")]);
    let calls = 0;
    const send = async (i: OutboxIssue) => {
      calls += 1;
      if (i.clientId === "a") throw new ApiError("Слишком большой файл", 400);
    };
    const first = await flushOutbox(send, store);
    expect(first).toEqual({ sent: 1, remaining: 1 });
    expect(store.items.get("a")?.error).toBe("Слишком большой файл");
    await flushOutbox(send, store);
    expect(calls).toBe(2);
  });

  it("tells a dropped connection from a server answer", () => {
    expect(isNetworkError(new TypeError("Failed to fetch"))).toBe(true);
    expect(isNetworkError(new ApiError("boom", 500))).toBe(false);
  });
});
