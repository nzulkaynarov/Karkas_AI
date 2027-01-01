import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Send } from "lucide-react";
import * as React from "react";
import { Link, useNavigate } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import {
  Button,
  Checkbox,
  Field,
  Notice,
  Panel,
  Progress,
  Select,
  YourTurn,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import type { NotificationItem, NotificationPrefs, Notifications } from "@/types/api";

const KEY = ["notifications"];

/** The bell in the top bar: how many new, and the way to them. */
export function NotificationBell() {
  const q = useQuery({ queryKey: KEY, queryFn: api.notifications, refetchInterval: 30000 });
  const unread = q.data?.unread ?? 0;
  return (
    <Link
      to="/notifications"
      aria-label={unread ? `Уведомления: ${unread} новых` : "Уведомления"}
      className="relative inline-flex size-control items-center justify-center rounded-md text-ink-2 hover:bg-sunken focus-visible:outline-2 focus-visible:outline-brand"
    >
      <Bell className="size-5" aria-hidden="true" />
      {unread > 0 && (
        <span className="absolute top-1.5 right-1 min-w-4 rounded-full bg-attention px-1 text-center text-caption font-semibold text-ink">
          {unread > 99 ? "99+" : unread}
        </span>
      )}
    </Link>
  );
}

/** «Уведомления»: each event once, here and in the chosen messenger; what comes is the person's choice. */
export function NotificationsPage() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: KEY, queryFn: api.notifications, refetchInterval: 30000 });
  const set = (v: Notifications) => qc.setQueryData(KEY, v);
  const readAllM = useMutation({ mutationFn: () => api.readNotifications(), onSuccess: set });
  const data = q.data;
  const fresh = (data?.items ?? []).filter((n) => !n.read);
  const earlier = (data?.items ?? []).filter((n) => n.read);

  return (
    <>
      <PageHeader title="Уведомления" sub="События, которые касаются вас." />
      {q.isError && (
        <Notice tone="danger" title="Страница не открылась">
          {q.error.message}
        </Notice>
      )}
      {data && (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
          <div className="flex min-w-0 flex-col gap-6">
            <Panel
              title="Новые"
              action={
                fresh.length > 0 ? (
                  <Button size="sm" variant="quiet" loading={readAllM.isPending} onClick={() => readAllM.mutate()}>
                    Прочитать все
                  </Button>
                ) : undefined
              }
            >
              {fresh.length === 0 ? (
                <p className="text-body-sm text-ink-2">Новых нет.</p>
              ) : (
                <ul className="flex flex-col">
                  {fresh.map((n) => (
                    <Row key={n.id} item={n} onRead={set} />
                  ))}
                </ul>
              )}
            </Panel>
            {earlier.length > 0 && (
              <Panel title="Раньше">
                <ul className="flex flex-col">
                  {earlier.map((n) => (
                    <Row key={n.id} item={n} onRead={set} />
                  ))}
                </ul>
              </Panel>
            )}
          </div>
          <div className="flex min-w-0 flex-col gap-6">
            <SettingsPanel data={data} onSaved={set} />
            <TelegramPanel data={data} onChanged={set} />
            <Panel title="Ответ за 24 часа">
              {data.answered_total === 0 ? (
                <p className="text-body-sm text-ink-2">За 30 дней ход к вам ещё не переходил.</p>
              ) : (
                <Progress
                  value={(100 * data.answered_within_day) / data.answered_total}
                  label={`${data.answered_within_day} из ${data.answered_total} передач хода`}
                />
              )}
              <p className="text-body-sm text-ink-2">
                Ход перешёл к вам — и вы ответили в течение суток. Считается по истории заданий и замечаний за 30
                дней.
              </p>
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}

function Row({ item: n, onRead }: { item: NotificationItem; onRead: (v: Notifications) => void }) {
  const navigate = useNavigate();
  const readM = useMutation({
    mutationFn: () => api.readNotifications(n.id),
    onSuccess: (v) => {
      onRead(v);
      if (n.link) navigate(n.link);
    },
  });
  return (
    <li className="flex flex-wrap items-start gap-3 border-b border-line py-3 first:pt-0 last:border-b-0 last:pb-0">
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          {n.kind === "ball" && !n.read && <YourTurn />}
          <span className="text-label text-ink">{n.title}</span>
        </div>
        <span className="text-body-sm whitespace-pre-line text-ink-2">
          {n.body && `${n.body} · `}
          {formatDay(n.created_at, true)}
        </span>
        {n.send_error && <span className="text-body-sm text-attention-ink">В Telegram не ушло: {n.send_error}</span>}
      </div>
      {(n.link || !n.read) && (
        <Button size="sm" variant="secondary" loading={readM.isPending} onClick={() => readM.mutate()}>
          {n.link ? "Открыть" : "Прочитано"}
        </Button>
      )}
    </li>
  );
}

const CHOICES: [keyof Omit<NotificationPrefs, "channel" | "ball">, string][] = [
  ["decisions", "Принято решение по моему замечанию"],
  ["documents", "Вышла новая версия документов моего раздела"],
  ["digest", "Сводка дня от ИИ-ГИП в 18:00"],
];

function SettingsPanel({ data, onSaved }: { data: Notifications; onSaved: (v: Notifications) => void }) {
  const [prefs, setPrefs] = React.useState<NotificationPrefs>(data.prefs);
  React.useEffect(() => setPrefs(data.prefs), [data.prefs]);
  const saveM = useMutation({ mutationFn: () => api.saveNotificationPrefs(prefs), onSuccess: onSaved });
  const changed = JSON.stringify(prefs) !== JSON.stringify(data.prefs);
  return (
    <Panel title="Настройка">
      <Field label="Куда присылать" htmlFor="notify-channel">
        <Select
          id="notify-channel"
          value={prefs.channel}
          onChange={(e) => setPrefs({ ...prefs, channel: e.target.value as NotificationPrefs["channel"] })}
        >
          <option value="portal">Только в портале</option>
          <option value="telegram" disabled={!data.telegram.linked}>
            Telegram{data.telegram.linked ? "" : " — сначала подключите"}
          </option>
        </Select>
      </Field>
      <div className="flex flex-col gap-3">
        <label className="flex items-start gap-3 text-body-sm text-ink">
          <Checkbox checked disabled aria-describedby="ball-always" />
          <span id="ball-always">Ход перешёл ко мне — всегда включено</span>
        </label>
        {CHOICES.map(([key, label]) => (
          <label key={key} className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={prefs[key]} onCheckedChange={(v) => setPrefs({ ...prefs, [key]: v === true })} />
            <span>{label}</span>
          </label>
        ))}
      </div>
      {saveM.isError && (
        <Notice tone="danger" title="Не сохранилось">
          {saveM.error.message}
        </Notice>
      )}
      <div>
        <Button disabled={!changed} loading={saveM.isPending} onClick={() => saveM.mutate()}>
          Сохранить
        </Button>
      </div>
    </Panel>
  );
}

function TelegramPanel({ data, onChanged }: { data: Notifications; onChanged: (v: Notifications) => void }) {
  const [link, setLink] = React.useState<string | null>(null);
  const linkM = useMutation({ mutationFn: api.linkTelegram, onSuccess: (r) => setLink(r.link) });
  const unlinkM = useMutation({ mutationFn: api.unlinkTelegram, onSuccess: onChanged });
  return (
    <Panel title="Telegram">
      {!data.telegram.available ? (
        <p className="text-body-sm text-ink-2">
          У объекта ещё нет бота в Telegram: его подключает ведущий объекта. Пока уведомления приходят только сюда.
        </p>
      ) : data.telegram.linked ? (
        <>
          <p className="text-body-sm text-ink">
            Telegram подключён: уведомления приходят в ваш чат с ботом объекта. В этом же чате можно спросить
            ИИ-ГИП: текстом, голосом, с фото или файлом.
          </p>
          <div>
            <Button variant="secondary" loading={unlinkM.isPending} onClick={() => unlinkM.mutate()}>
              Отключить
            </Button>
          </div>
        </>
      ) : link ? (
        <>
          <p className="text-body-sm text-ink">
            Откройте ссылку в Telegram и нажмите «Запустить». Ссылка действует час и только для вас.
          </p>
          <div>
            <Button asChild>
              <a href={link} target="_blank" rel="noreferrer">
                <Send aria-hidden="true" />
                Открыть Telegram
              </a>
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className="text-body-sm text-ink-2">
            Уведомления придут в Telegram, когда вы свяжете с ним свой чат. Там же можно будет спросить ИИ-ГИП.
          </p>
          <div>
            <Button variant="secondary" loading={linkM.isPending} onClick={() => linkM.mutate()}>
              <Send aria-hidden="true" />
              Подключить Telegram
            </Button>
          </div>
          {linkM.isError && (
            <Notice tone="danger" title="Ссылка не создалась">
              {linkM.error.message}
            </Notice>
          )}
        </>
      )}
    </Panel>
  );
}
