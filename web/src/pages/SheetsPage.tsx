import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useParams } from "react-router-dom";

import { Button, Card, Notice, formatDay } from "@/components/ui";
import { api } from "@/lib/api";

/**
 * What the link of a handed album opens on a phone, without signing in: this album alone, of
 * the release marked «отдан» last (work plan, step 3, item 5).
 */
export function SheetsPage() {
  const { code = "" } = useParams();
  const sheetsQ = useQuery({
    queryKey: ["site", code],
    queryFn: () => api.getSiteSheets(code),
    retry: false,
  });
  const shown = sheetsQ.data;
  return (
    <div className="mx-auto flex max-w-md flex-col gap-4">
      <div className="text-caption font-bold text-ink-3">
        {shown?.sheets === false ? "АЛЬБОМ" : "ЛИСТЫ ДЛЯ РАБОТЫ"}
      </div>
      {sheetsQ.isLoading && <p className="text-body text-ink-2">Открываю…</p>}
      {sheetsQ.isError && (
        <>
          <h1 className="text-h1 text-ink">Ссылка больше не действует</h1>
          <Notice tone="danger" title="По этой ссылке листов нет">
            Попросите новую у того, кто её дал.
          </Notice>
        </>
      )}
      {shown && (
        <>
          <h1 className="text-h1 text-ink">{shown.title}</h1>
          {shown.replaced_at && (
            <Notice
              tone="attention"
              title={`${shown.sheets ? "Листы заменены" : "Альбом заменён"} ${formatDay(shown.replaced_at)}`}
            >
              Теперь действует выпуск {shown.release}. По прежним распечаткам не работайте.
            </Notice>
          )}
          <Card className="flex flex-col gap-3 p-4">
            <div>
              <div className="text-body text-ink">
                <strong>Выпуск {shown.release}</strong> от {formatDay(shown.made_at)}
              </div>
              <div className="text-body-sm text-ink-2">Один файл PDF, страниц: {shown.pages}</div>
            </div>
            <Button asChild block>
              <a href={shown.url} target="_blank" rel="noreferrer">
                <FileText aria-hidden="true" />
                {shown.sheets ? "Открыть листы" : "Открыть альбом"}
              </a>
            </Button>
          </Card>
          {shown.sheets && (
            <div className="text-body-sm text-ink-2">
              На каждом листе в углу стоит код. Наведите на него камеру: портал скажет, не устарела
              ли распечатка.
            </div>
          )}
          <div className="text-body-sm text-ink-2">Вопросы — к тому, кто дал эту ссылку.</div>
        </>
      )}
    </div>
  );
}
