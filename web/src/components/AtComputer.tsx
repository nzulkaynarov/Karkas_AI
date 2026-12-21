import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Send } from "lucide-react";
import * as React from "react";
import { useLocation } from "react-router-dom";

import { Button, Card, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useIsPhone } from "@/lib/useIsPhone";

/**
 * On a phone, one block in place of the buttons of an irreversible step (plan Ш3): why it is
 * done at a computer, and a link the person sends themselves or copies. Elsewhere: nothing.
 *
 * Irreversible here: sending a stage package, admitting a result or a package, entering a
 * signature for a party, signing or returning as a reviewer, accepting a size change,
 * confirming the object's class. Viewing, issues, answers and «Устранено» stay on the phone.
 */
export function AtComputer({ what, why, className }: { what: string; why: string; className?: string }) {
  const phone = useIsPhone();
  const { pathname, search } = useLocation();
  const qc = useQueryClient();
  const [copied, setCopied] = React.useState(false);
  const link = `${pathname}${search}`;
  const sendM = useMutation({
    mutationFn: () => api.sendSelfLink(link, what),
    onSuccess: (view) => qc.setQueryData(["notifications"], view),
  });
  if (!phone) return null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${link}`);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <Card className={className ?? "mb-6 flex flex-col gap-3 p-4"}>
      <Notice title={`${what} — за компьютером`}>{why}</Notice>
      <Button block loading={sendM.isPending} disabled={sendM.isSuccess} onClick={() => sendM.mutate()}>
        {sendM.isSuccess ? <Check aria-hidden="true" /> : <Send aria-hidden="true" />}
        {sendM.isSuccess ? "Ссылка отправлена" : "Отправить ссылку себе"}
      </Button>
      <Button block variant="quiet" onClick={() => void copy()}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        {copied ? "Ссылка скопирована" : "Скопировать ссылку"}
      </Button>
      {sendM.isError ? (
        <p role="alert" className="text-caption text-danger-ink">
          {sendM.error.message}
        </p>
      ) : (
        <p className="text-caption text-ink-2">
          Ссылка придёт в уведомления портала и в Telegram, если он подключён.
        </p>
      )}
    </Card>
  );
}
