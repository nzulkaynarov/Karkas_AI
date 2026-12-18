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
      <div className="flex min-h-[60vh] items-center justify-center p-6 text-stone-600">
        Проверка версии чертежа...
      </div>
    );
  }

  const data = statusQ.data;
  if (!data) {
    return (
      <div className="mx-auto max-w-lg p-6 text-center text-red-700">
        Не удалось получить статус пакета.
      </div>
    );
  }

  const palette = {
    green: {
      bg: "bg-emerald-50",
      border: "border-emerald-600",
      text: "text-emerald-800",
      icon: <CheckCircle2 className="size-12 text-emerald-700" />,
    },
    amber: {
      bg: "bg-amber-50",
      border: "border-amber-600",
      text: "text-amber-800",
      icon: <AlertTriangle className="size-12 text-amber-700" />,
    },
    red: {
      bg: "bg-red-50",
      border: "border-red-600",
      text: "text-red-800",
      icon: <OctagonAlert className="size-12 text-red-700" />,
    },
  }[data.traffic_light];

  return (
    <div className={`min-h-[80vh] rounded-2xl p-4 sm:p-8 ${palette.bg}`}>
      <Card className={`mx-auto max-w-lg border-4 p-6 sm:p-8 ${palette.border}`}>
        <div className="flex items-center gap-4">
          {palette.icon}
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-stone-500">
              QR-контроль актуальности
            </div>
            <h1 className={`mt-1 text-2xl font-extrabold leading-tight ${palette.text}`}>
              {data.headline}
            </h1>
          </div>
        </div>

        <p className="mt-4 text-base text-stone-800">{data.message}</p>

        <div className="mt-5 space-y-2 rounded-xl border border-stone-200 bg-stone-50 p-4 text-sm text-stone-700">
          <div>
            <strong>Пакет:</strong> {data.pkg}
          </div>
          <div>
            <strong>Версия на распечатке:</strong> {data.version}
          </div>
          {data.current_approved_version && (
            <div>
              <strong>Актуальная утверждённая:</strong> {data.current_approved_version}
            </div>
          )}
          {data.signoff && (
            <div>
              <strong>Утвердил:</strong> {data.signoff.approver_name} ({data.signoff.approver_role})
            </div>
          )}
        </div>

        <div className="mt-6 flex flex-col gap-3">
          {data.latest_pdf_url && (
            <a
              href={data.latest_pdf_url}
              className="inline-flex min-h-[48px] w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-5 text-base font-semibold text-white hover:bg-slate-800"
            >
              <FileText className="size-5" />
              Открыть актуальный чертёж (PDF)
            </a>
          )}
          <Link
            to="/packages"
            className="inline-flex min-h-[44px] w-full items-center justify-center rounded-xl border border-stone-300 bg-white px-4 text-sm font-medium text-stone-800 hover:bg-stone-50"
          >
            Перейти в кабинет пакетов
          </Link>
        </div>
      </Card>
    </div>
  );
}
