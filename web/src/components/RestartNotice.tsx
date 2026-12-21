import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Notice } from "@/components/ui";
import { api } from "@/lib/api";

const SEEN_KEY = "karkas.restart-seen";

/** «Портал перезапустится в HH:MM»: shown to everyone in the portal once a restart is announced (plan К10). */
export function RestartNotice() {
  const q = useQuery({
    queryKey: ["ops-restart"],
    queryFn: api.getRestart,
    refetchInterval: 60_000,
  });
  const [seen, setSeen] = useState(() => sessionStorage.getItem(SEEN_KEY));
  const at = q.data?.at;
  if (!at || seen === at) return null;
  const time = new Date(at).toLocaleTimeString("ru-RU", {
    hour: "2-digit",
    minute: "2-digit",
  });
  return (
    <Notice
      tone="attention"
      title={`Портал перезапустится в ${time}, на полминуты`}
      className="mb-6"
      action={
        <Button
          size="sm"
          variant="quiet"
          onClick={() => {
            sessionStorage.setItem(SEEN_KEY, at);
            setSeen(at);
          }}
        >
          Понятно
        </Button>
      }
    >
      Сохраните то, что вводите: страница перезагрузится.
    </Notice>
  );
}
