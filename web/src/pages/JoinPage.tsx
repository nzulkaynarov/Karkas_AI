import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { CabinetLayout } from "@/components/layout";
import { Button, Card, Field, Input, Notice, formatDay } from "@/components/ui";
import { api } from "@/lib/api";
import type { AuthMe } from "@/types/api";

/** «Вход по приглашению»: a personal link opens the object on this device. */
export function JoinPage({ onJoined }: { onJoined: (me: AuthMe) => void }) {
  const { token = "" } = useParams();
  const inviteQ = useQuery({ queryKey: ["invite", token], queryFn: () => api.getInvite(token), retry: false });
  const [name, setName] = useState("");
  useEffect(() => {
    if (inviteQ.data) setName(inviteQ.data.name);
  }, [inviteQ.data]);
  const joinM = useMutation({ mutationFn: () => api.join(token, name), onSuccess: onJoined });
  const invite = inviteQ.data;

  return (
    <CabinetLayout title={invite?.object_name}>
      <Card className="mt-8 flex flex-col gap-5 p-8">
        <h1 className="text-display text-ink">Вас пригласили в объект</h1>
        {inviteQ.isPending ? (
          <p className="text-body-sm text-ink-3">Проверяем ссылку…</p>
        ) : inviteQ.isError ? (
          <Notice tone="danger" title="По этой ссылке войти нельзя">
            {inviteQ.error.message}
          </Notice>
        ) : invite ? (
          <form
            className="flex flex-col gap-5"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) joinM.mutate();
            }}
          >
            <p className="text-body text-ink-2">
              {invite.invited_by} приглашает вас как {invite.works_as.toLowerCase()} объекта «{invite.object_name}».
              Ссылка личная и действует до {formatDay(invite.expires_at)}.
            </p>
            <Field label="Как к вам обращаться" htmlFor="join-name">
              <Input id="join-name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
            </Field>
            {joinM.isError && (
              <Notice tone="danger" title="Войти не удалось">
                {joinM.error.message}
              </Notice>
            )}
            <Button type="submit" className="w-full" disabled={!name.trim()} loading={joinM.isPending}>
              Войти в объект
            </Button>
            <p className="text-body-sm text-ink-2">
              Дальше портал узнает вас на этом устройстве сам. Чтобы войти с другого, попросите новую ссылку у того,
              кто ведёт объект.
            </p>
          </form>
        ) : null}
      </Card>
    </CabinetLayout>
  );
}
