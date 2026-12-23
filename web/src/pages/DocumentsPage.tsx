import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { Link, Navigate, useSearchParams } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import {
  Badge,
  Button,
  Notice,
  Num,
  Panel,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  OriginMark,
  type Tone,
  formatDay,
  formatUsd,
} from "@/components/ui";
import { accuracyText } from "@/components/Accuracy";
import { Releases } from "@/components/Releases";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import type { PackageSummary } from "@/types/api";

const LIGHT_TONE: Record<PackageSummary["traffic_light"], Tone> = {
  green: "ok",
  amber: "attention",
  red: "danger",
  empty: "neutral",
};

export function PackageState({ pkg }: { pkg: PackageSummary }) {
  return <Badge variant={LIGHT_TONE[pkg.traffic_light]}>{pkg.status_label}</Badge>;
}

/**
 * «Документы»: the object's archive. Contractor packages are built from the model by the
 * calculation; each opens on its own page. `?tab=views` shows the finished renders.
 */
export function DocumentsPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const [params, setParams] = useSearchParams();
  const tab = (["views", "results"] as const).find((t) => t === params.get("tab")) ?? "packages";
  const team = hasRole(user, "foreman");
  const packagesQ = useQuery({ queryKey: ["packages"], queryFn: api.listPackages });
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget });
  const visualsQ = useQuery({ queryKey: ["visuals"], queryFn: api.listVisuals });
  const resultsQ = useQuery({ queryKey: ["task-results"], queryFn: api.listApprovedResults, enabled: team });
  const results = resultsQ.data ?? [];
  const rebuildM = useMutation({
    mutationFn: () => api.triggerRebuild("packages_only"),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const packages = packagesQ.data ?? [];
  const budget = budgetQ.data;
  const costOf = (pkg: string) => budget?.packages.find((b) => b.pkg === pkg)?.total_usd;
  const visuals = visualsQ.data ?? [];

  // `?pkg=` is the former address of a package.
  const legacyPkg = params.get("pkg");
  if (legacyPkg) return <Navigate to={`/documents/${encodeURIComponent(legacyPkg)}`} replace />;

  return (
    <>
      <PageHeader
        title="Документы"
        sub="Пакеты, документы и готовые результаты заданий объекта."
        actions={
          isGip && (
            <Button loading={rebuildM.isPending} onClick={() => rebuildM.mutate()}>
              <RefreshCw aria-hidden="true" />
              Пересобрать пакеты
            </Button>
          )
        }
      />
      {rebuildM.isSuccess && (
        <Notice tone="info" title="Пакеты пересобираются" className="mb-4">
          Ход работы виден вверху страницы.
        </Notice>
      )}
      {rebuildM.isError && (
        <Notice tone="danger" title="Пересборку не удалось поставить в очередь" className="mb-4">
          {rebuildM.error.message}
        </Notice>
      )}
      {team && (
        <div className="mb-6">
          <Releases />
        </div>
      )}
      <Tabs
        value={tab}
        onValueChange={(value) => setParams(value === "packages" ? {} : { tab: value }, { replace: true })}
      >
        <TabsList aria-label="Документы">
          <TabsTrigger value="packages">
            Пакеты исполнителям <span className="text-ink-3">· {packages.length}</span>
          </TabsTrigger>
          {team && (
            <TabsTrigger value="results">
              Результаты заданий <span className="text-ink-3">· {results.length}</span>
            </TabsTrigger>
          )}
          <TabsTrigger value="views">
            Виды <span className="text-ink-3">· {visuals.length}</span>
          </TabsTrigger>
        </TabsList>

        <TabsContent value="packages" className="flex flex-col gap-6 pt-6">
          <div className="overflow-x-auto rounded-lg border border-line bg-surface">
            <Table>
              <THead>
                <TR>
                  <TH>Пакет</TH>
                  <TH>Версия</TH>
                  <TH>Состояние</TH>
                  <TH>Комплект</TH>
                  <TH className="text-right">
                    Затраты{budget?.accuracy_class ? ` · класс ${budget.accuracy_class}` : ""}
                  </TH>
                </TR>
              </THead>
              <TBody>
                {packages.map((p) => {
                  const present = p.mandatory_slots.filter((s) => s.present).length;
                  const cost = costOf(p.pkg);
                  return (
                    <TR key={p.pkg}>
                      <TD>
                        <Link to={`/documents/${p.pkg}`} className="text-label text-brand hover:underline">
                          {p.title}
                        </Link>
                      </TD>
                      <TD>
                        <Num>{p.current_version ?? "—"}</Num>
                      </TD>
                      <TD>
                        <PackageState pkg={p} />
                      </TD>
                      <TD>
                        <Badge variant={present === p.mandatory_slots.length ? "ok" : "attention"}>
                          {present} из {p.mandatory_slots.length} документов
                        </Badge>
                      </TD>
                      <TD className="text-right">
                        <Num>{cost != null ? formatUsd(cost) : "—"}</Num>
                      </TD>
                    </TR>
                  );
                })}
                {budget && (
                  <TR>
                    <TD className="text-label">Итого по пакетам</TD>
                    <TD colSpan={3} className="text-body-sm text-ink-2">
                      {accuracyText(budget)}
                      {budget.accuracy_basis && `, ${budget.accuracy_basis}`}
                    </TD>
                    <TD className="text-right">
                      <Num>{formatUsd(budget.subtotal_usd)}</Num>
                    </TD>
                  </TR>
                )}
              </TBody>
            </Table>
          </div>
          {budget && (
            <Panel
              title="Смета затрат"
              action={
                <Button asChild variant="secondary" size="sm">
                  <a href="/api/budget/xlsx" download={budget.xlsx_file}>
                    <Download aria-hidden="true" />
                    Скачать смету
                  </a>
                </Button>
              }
            >
              <p className="text-body">
                Прямые затраты <Num>{formatUsd(budget.subtotal_usd)}</Num> + резерв {budget.contingency_pct} %{" "}
                <Num>{formatUsd(budget.reserve_usd)}</Num> = <Num>{formatUsd(budget.grand_total_usd)}</Num>
              </p>
              <p className="text-body-sm text-ink-2">
                {accuracyText(budget)}
                {budget.accuracy_basis && `, ${budget.accuracy_basis}`}
              </p>
              {budget.pkg04_excluded_openings_usd > 0 && (
                <p className="text-body-sm text-ink-2">
                  Окна и двери (<Num>{formatUsd(budget.pkg04_excluded_openings_usd)}</Num>) считаются в пакете
                  изделий, а не в общестрое, чтобы не учесть их дважды.
                </p>
              )}
            </Panel>
          )}
          <p className="text-body-sm text-ink-2">
            В каждом пакете четыре документа: задание и запрос цены, чертежи, схемы, ведомость
            материалов. На каждом листе QR-код: по нему видно, действует ли версия.
          </p>
        </TabsContent>

        <TabsContent value="results" className="pt-6">
          {results.length === 0 ? (
            <p className="text-body-sm text-ink-2">
              Готовых результатов пока нет. Они появляются здесь, когда результат допущен, а если его подписывают снаружи, — подписан.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-line bg-surface">
              <Table>
                <THead>
                  <TR>
                    <TH>Материал</TH>
                    <TH>Из задания</TH>
                    <TH>Кто сделал</TH>
                    <TH>Как попал в архив</TH>
                    <TH>Допустил и подписал</TH>
                  </TR>
                </THead>
                <TBody>
                  {results.map((r) => (
                    <TR key={`${r.task_id}-${r.version}`}>
                      <TD>
                        <div className="text-label text-ink">
                          {r.task_title} <Num>v{r.version}</Num>
                        </div>
                        <div className="flex flex-wrap gap-x-3">
                          {r.files.map((f) => (
                            <a key={f.name} href={f.url} className="text-body-sm text-brand hover:underline">
                              {f.name}
                            </a>
                          ))}
                        </div>
                      </TD>
                      <TD>
                        <Link to={`/tasks/${r.task_id}`} className="text-body-sm text-brand hover:underline">
                          {r.task_title}
                        </Link>
                        <div className="text-caption text-ink-3">{r.domain_label}</div>
                      </TD>
                      <TD className="text-body-sm">{r.absent_section ? "Нет человека" : r.made_by}</TD>
                      <TD>
                        {r.made_by === r.entered_by ? (
                          <span className="text-body-sm">{r.how}</span>
                        ) : (
                          <OriginMark kind="proxy">{r.how}</OriginMark>
                        )}
                      </TD>
                      <TD>
                        <div className="flex flex-col items-start gap-1">
                          {r.absent_section ? (
                            <OriginMark kind="proxy" className="whitespace-normal">
                              Внёс и допустил {r.approved_by}
                            </OriginMark>
                          ) : (
                            <OriginMark kind="admit">Допустил {r.approved_by}</OriginMark>
                          )}
                          {r.signed_by_name && (
                            <OriginMark
                              kind={r.signed_stand_in ? "human" : "signed"}
                              className="whitespace-normal"
                            >
                              {r.signed_stand_in
                                ? `Принято за сторону «${r.signed_by_label}»`
                                : `Подписал ${r.signed_by_name}`}
                            </OriginMark>
                          )}
                        </div>
                        <div className="text-caption text-ink-3">{formatDay(r.approved_at)}</div>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          )}
        </TabsContent>

        <TabsContent value="views" className="pt-6">
          {visuals.length === 0 ? (
            <p className="text-body-sm text-ink-2">Видов пока нет.</p>
          ) : (
            <div className="grid gap-4 md:grid-cols-3">
              {visuals.map((v) => (
                <a
                  key={v.id}
                  href={v.image_url}
                  target="_blank"
                  rel="noreferrer"
                  className="overflow-hidden rounded-lg border border-line bg-surface hover:border-line-strong"
                >
                  <img src={v.image_url} alt={v.title} className="aspect-video w-full object-cover" />
                  <span className="block p-3">
                    <span className="block text-label text-ink">{v.title}</span>
                    <span className="block text-body-sm text-ink-2">{v.subtitle}</span>
                  </span>
                </a>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>
    </>
  );
}
