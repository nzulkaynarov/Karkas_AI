import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileText, OctagonAlert } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { Card } from "@/components/ui";
import { api } from "@/lib/api";

export function StatusPage() {
  const { pkg = "", version = "" } = useParams();
  const statusQ = useQuery({
    queryKey: ["qrStatus", pkg, version],
    queryFn: () => api.getQrStatus(pkg, version),
    enabled: Boolean(pkg && version),
  });

  if (statusQ.isLoading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center p-6 text-ink-2">
        Проверка версии чертежа...
      </div>
    );
  }

  const data = statusQ.data;
  if (!data) {
    return (
      <div className="mx-auto max-w-lg p-6 text-center text-danger-ink">
        Не удалось получить статус пакета.
      </div>
    );
  }

  const palette = {
    green: {
      bg: "bg-ok-tint",
      border: "border-ok",
      text: "text-ok-ink",
      icon: <CheckCircle2 className="size-12 text-ok-ink" />,
    },
    amber: {
      bg: "bg-attention-tint",
      border: "border-attention",
      text: "text-attention-ink",
      icon: <AlertTriangle className="size-12 text-attention-ink" />,
    },
    red: {
      bg: "bg-danger-tint",
      border: "border-danger",
      text: "text-danger-ink",
      icon: <OctagonAlert className="size-12 text-danger-ink" />,
    },
  }[data.traffic_light];

  return (
    <div className={`min-h-[80vh] rounded-lg p-4 sm:p-8 ${palette.bg}`}>
      <Card className={`mx-auto max-w-lg border-4 p-6 sm:p-8 ${palette.border}`}>
        <div className="flex items-center gap-4">
          {palette.icon}
          <div>
            <div className="text-caption font-bold text-ink-3">
              Проверка распечатки
            </div>
            <h1 className={`mt-1 text-h1 font-extrabold leading-tight ${palette.text}`}>
              {data.headline}
            </h1>
          </div>
        </div>

        <p className="mt-4 text-body text-ink">{data.message}</p>

        <div className="mt-6 space-y-2 rounded-lg border border-line bg-sunken p-4 text-body-sm text-ink-2">
          <div>
            <strong>Пакет:</strong> {data.title || data.pkg}
          </div>
          <div>
            <strong>Версия на распечатке:</strong> {data.version}
          </div>
          {data.current_approved_version && (
            <div>
              <strong>Актуальная подписанная:</strong> {data.current_approved_version}
            </div>
          )}
          {data.signoff && (
            <div>
              <strong>Подписал снаружи:</strong> {data.signoff.approver_name},{" "}
              {new Date(data.signoff.approved_at).toLocaleDateString("ru-RU", {
                day: "numeric",
                month: "long",
                year: "numeric",
              })}
            </div>
          )}
        </div>

        <div className="mt-6 flex flex-col gap-3">
          {data.latest_pdf_url && (
            <a
              href={data.latest_pdf_url}
              className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-lg bg-brand px-6 text-body font-semibold text-on-brand hover:bg-brand"
            >
              <FileText className="size-5" />
              Открыть актуальный чертёж (PDF)
            </a>
          )}
          <Link
            to="/documents"
            className="inline-flex min-h-control w-full items-center justify-center rounded-lg border border-line-strong bg-surface px-4 text-body-sm font-medium text-ink hover:bg-sunken"
          >
            Перейти к документам
          </Link>
        </div>
      </Card>
    </div>
  );
}
