import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";
import {
  OUTBOX_CHANGED_EVENT,
  type OutboxIssue,
  flushOutbox,
  idbOutboxStore,
  outboxAvailable,
} from "@/lib/outbox";

const RETRY_MS = 30_000;

export function sendQueuedIssue(item: OutboxIssue) {
  return api.createIssue({
    title: item.title,
    description: item.description,
    ball: item.ball,
    location: item.location,
    files: item.files,
    blocksWork: item.blocksWork,
    clientId: item.clientId,
  });
}

/** Queued issues on this device; flushes on start, when the network returns and every 30 s. */
export function useOutbox() {
  const qc = useQueryClient();
  const [items, setItems] = useState<OutboxIssue[]>([]);

  const refresh = useCallback(async () => {
    if (!outboxAvailable()) return;
    try {
      setItems(await idbOutboxStore.all());
    } catch {
      setItems([]);
    }
  }, []);

  const flush = useCallback(async () => {
    if (!outboxAvailable()) return;
    try {
      const { sent } = await flushOutbox(sendQueuedIssue);
      if (sent > 0) {
        void qc.invalidateQueries({ queryKey: ["issues"] });
        void qc.invalidateQueries({ queryKey: ["rfcs"] });
      }
    } finally {
      await refresh();
    }
  }, [qc, refresh]);

  useEffect(() => {
    void flush();
    const onChange = () => void refresh();
    const onOnline = () => void flush();
    window.addEventListener(OUTBOX_CHANGED_EVENT, onChange);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener(OUTBOX_CHANGED_EVENT, onChange);
      window.removeEventListener("online", onOnline);
    };
  }, [flush, refresh]);

  const waiting = items.filter((i) => !i.error).length;
  useEffect(() => {
    if (waiting === 0) return;
    const timer = window.setInterval(() => void flush(), RETRY_MS);
    return () => window.clearInterval(timer);
  }, [waiting, flush]);

  return { items, waiting, failed: items.filter((i) => i.error), flush };
}
