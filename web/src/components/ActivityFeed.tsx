import { Link } from "react-router-dom";

import { formatWhen } from "@/components/issues";
import { Card } from "@/components/ui";
import type { ActivityItem } from "@/types/api";

/** «Что изменилось»: the object's latest events, newest first, each leading to its record. */
export function ActivityFeed({ items, loading }: { items?: ActivityItem[]; loading: boolean }) {
  if (loading) return <p className="text-body-sm text-ink-3">Загрузка…</p>;
  if (!items || items.length === 0) return <Card className="p-6 text-body-sm text-ink-2">Изменений пока нет.</Card>;
  return (
    <ul className="space-y-1 rounded-lg border border-line bg-surface p-2">
      {items.map((item) => {
        const body = (
          <>
            <span className="block font-medium text-ink">{item.title}</span>
            <span className="block text-body-sm text-ink-2">
              {[item.detail, formatWhen(item.at)].filter(Boolean).join(" · ")}
            </span>
          </>
        );
        return (
          <li key={`${item.kind}-${item.title}-${item.at}`}>
            {item.link ? (
              <Link
                to={item.link}
                className="block rounded-md px-3 py-2 hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
              >
                {body}
              </Link>
            ) : (
              <div className="px-3 py-2">{body}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
