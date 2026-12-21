import { useQuery } from "@tanstack/react-query";

import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/utils";

/**
 * «Правка шаблона объекта не принята» (plan К2): above every page for the ГИП while the
 * object template on disk does not read. The portal works by the last version that read;
 * the strip has no «Понятно» and goes away by itself once the file is fixed.
 */
export function TemplateNotice() {
  const q = useQuery({
    queryKey: ["object-template"],
    queryFn: api.getTemplateStatus,
    refetchInterval: 60_000,
  });
  const refused = q.data?.refused;
  if (!refused) return null;
  const works = refused.good_since
    ? `Портал работает по прежней версии шаблона, сохранённой ${formatDay(refused.good_since, true)}.`
    : "Прежней исправной версии нет: страницы объекта не открываются, пока файл не исправлен.";
  return (
    <Notice
      tone="attention"
      title={refused.missing ? "Файл шаблона объекта не найден" : "Правка шаблона объекта не принята"}
      className="mb-6"
    >
      {refused.reason} {works}{" "}
      {refused.missing ? "Верните файл на место." : "Исправьте файл — полоса уйдёт сама."}
      <div className="mt-2 text-ink-2">
        <span className="font-mono text-data">{refused.file}</span> ·{" "}
        {refused.missing ? "замечено" : "изменён"} {formatDay(refused.changed_at, true)}
      </div>
    </Notice>
  );
}
