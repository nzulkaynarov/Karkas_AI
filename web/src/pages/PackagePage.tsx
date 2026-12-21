import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Download, FileUp, Stamp } from "lucide-react";
import * as React from "react";
import { Link, useParams } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  Field,
  FileRow,
  Input,
  Notice,
  OriginMark,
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
  formatBytes,
  formatUsd,
} from "@/components/ui";
import { AccuracyNote } from "@/components/Accuracy";
import { AtComputer } from "@/components/AtComputer";
import { api } from "@/lib/api";
import { hasRole, useAuth } from "@/lib/auth";
import { useIsPhone } from "@/lib/useIsPhone";
import { PackageState } from "@/pages/DocumentsPage";
import type { PackageSummary } from "@/types/api";

/**
 * A contractor package: what it holds (documents, harnesses, bill of materials), its versions
 * and what changed, approval (ГИП) and the facts — cost from the estimate and the QR check.
 */
export function PackagePage() {
  const { pkg: pkgId = "" } = useParams();
  const packagesQ = useQuery({ queryKey: ["packages"], queryFn: api.listPackages });
  const pkg = packagesQ.data?.find((p) => p.pkg === pkgId);

  if (packagesQ.isPending) return <p className="text-body-sm text-ink-3">Загрузка…</p>;
  if (!pkg) {
    return (
      <Notice tone="attention" title="Такого пакета нет">
        <Link to="/documents" className="underline">
          Все документы
        </Link>
      </Notice>
    );
  }
  return <PackageView pkg={pkg} />;
}

function PackageView({ pkg }: { pkg: PackageSummary }) {
  const { user } = useAuth();
  const phone = useIsPhone();
  const current = pkg.current_version;
  // On a phone admitting is done at a computer (plan Ш3): the block, then what can be viewed.
  const canAdmit =
    hasRole(user, "gip") &&
    current !== null &&
    pkg.signed_version !== current &&
    pkg.admitted_version !== current &&
    pkg.files.some((f) => f.extension === ".pdf");
  return (
    <>
      <nav aria-label="Путь" className="mb-2 text-body-sm text-ink-2">
        <Link to="/documents" className="hover:underline">
          Документы
        </Link>{" "}
        / {pkg.title}
      </nav>
      <PageHeader
        title={pkg.title}
        sub={pkg.current_version ? `Версия ${pkg.current_version}` : "Ещё не собран"}
        actions={
          <>
            <PackageState pkg={pkg} />
            {pkg.current_version && <Num>{pkg.current_version}</Num>}
          </>
        }
      />
      {canAdmit && (
        <AtComputer
          what="Допуск версии"
          why="Допущенная версия войдёт в пакет стадии: проверьте чертежи на большом экране."
        />
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          <Contents pkg={pkg} />
          <Preview pkg={pkg} />
          <Versions pkg={pkg} />
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          {!phone && <Approval pkg={pkg} />}
          <Facts pkg={pkg} />
        </div>
      </div>
    </>
  );
}

function Contents({ pkg }: { pkg: PackageSummary }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const uploadM = useMutation({
    mutationFn: (file: File) => api.uploadPackageFile(pkg.pkg, file),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["packages"] }),
  });
  return (
    <Panel
      title="Состав пакета"
      action={
        hasRole(user, "gip") && (
          <Button asChild variant="secondary" size="sm" loading={uploadM.isPending}>
            <label className="cursor-pointer">
              <FileUp aria-hidden="true" />
              Добавить файл
              <input
                type="file"
                multiple
                className="sr-only"
                onChange={(e) => {
                  Array.from(e.target.files ?? []).forEach((file) => uploadM.mutate(file));
                  e.target.value = "";
                }}
              />
            </label>
          </Button>
        )
      }
    >
      <ul className="flex flex-wrap gap-2" aria-label="Обязательные документы">
        {pkg.mandatory_slots.map((slot) => (
          <li key={slot.slot}>
            <Badge variant={slot.present ? "ok" : "attention"}>{slot.label.split(" — ")[1] ?? slot.label}</Badge>
          </li>
        ))}
      </ul>
      {uploadM.isError && (
        <Notice tone="danger" title="Файл не добавлен">
          {uploadM.error.message}
        </Notice>
      )}
      <div>
        {pkg.files.length === 0 && <p className="text-body-sm text-ink-2">В пакете пока нет файлов.</p>}
        {pkg.files.map((f) => (
          <FileRow
            key={f.name}
            // A mandatory file by what it is; a file someone added keeps the name they gave it.
            name={pkg.mandatory_slots.find((s) => s.matched_files.includes(f.name))?.label ?? f.name}
            href={f.download_url}
            meta={`${fileKind(f.extension)} · ${formatBytes(f.size_bytes)}`}
            right={
              <a href={f.download_url} download aria-label={`Скачать ${f.name}`} className="text-ink-2">
                <Download className="size-5" aria-hidden="true" />
              </a>
            }
          />
        ))}
      </div>
    </Panel>
  );
}

function Preview({ pkg }: { pkg: PackageSummary }) {
  const pdfs = pkg.files.filter((f) => f.extension === ".pdf");
  const wirevizQ = useQuery({ queryKey: ["wireviz"], queryFn: api.listWireViz });
  const harnesses = (wirevizQ.data ?? []).filter((d) => d.pkg === pkg.pkg);
  const [pdfName, setPdfName] = React.useState<string | null>(null);
  const pdf = pdfs.find((f) => f.name === pdfName) ?? pdfs.find((f) => f.name.startsWith("02_")) ?? pdfs[0];

  return (
    <Panel title="Просмотр">
      <Tabs defaultValue="bom">
        <TabsList aria-label="Просмотр пакета">
          <TabsTrigger value="bom">Ведомость материалов</TabsTrigger>
          {pdfs.length > 0 && <TabsTrigger value="pdf">Чертежи и задание</TabsTrigger>}
          {harnesses.length > 0 && <TabsTrigger value="harness">Жгуты и клеммы</TabsTrigger>}
        </TabsList>
        <TabsContent value="bom" className="pt-4">
          <BomPreview pkg={pkg.pkg} />
        </TabsContent>
        <TabsContent value="pdf" className="flex flex-col gap-3 pt-4">
          <div className="flex flex-wrap gap-2">
            {pdfs.map((f) => (
              <Button
                key={f.name}
                size="sm"
                variant={f.name === pdf?.name ? "primary" : "secondary"}
                onClick={() => setPdfName(f.name)}
              >
                {f.name}
              </Button>
            ))}
          </div>
          {pdf && (
            <iframe
              title={pdf.name}
              src={pdf.download_url}
              className="h-130 w-full rounded-md border border-line bg-sunken"
            />
          )}
        </TabsContent>
        <TabsContent value="harness" className="flex flex-col gap-6 pt-4">
          {harnesses.map((d) => (
            <section key={d.stem} aria-label={d.title} className="flex flex-col gap-3">
              <h3 className="text-h3 text-ink">{d.title}</h3>
              {d.svg_url ? (
                <div className="overflow-x-auto rounded-md border border-line bg-surface p-2">
                  <img src={d.svg_url} alt={d.title} className="max-w-full" />
                </div>
              ) : (
                <Notice tone="danger" title="Схема не построена">
                  {d.error}
                </Notice>
              )}
              {d.bom_rows.length > 0 && (
                <div className="overflow-x-auto">
                  <Table>
                    <THead>
                      <TR>
                        {Object.keys(d.bom_rows[0]).map((k) => (
                          <TH key={k}>{k}</TH>
                        ))}
                      </TR>
                    </THead>
                    <TBody>
                      {d.bom_rows.map((r, ri) => (
                        <TR key={ri}>
                          {Object.values(r).map((v, ci) => (
                            <TD key={ci}>{v}</TD>
                          ))}
                        </TR>
                      ))}
                    </TBody>
                  </Table>
                </div>
              )}
            </section>
          ))}
        </TabsContent>
      </Tabs>
    </Panel>
  );
}

function BomPreview({ pkg }: { pkg: string }) {
  const { user } = useAuth();
  const bomQ = useQuery({ queryKey: ["bom-preview", pkg], queryFn: () => api.getBomPreview(pkg) });
  const verifyM = useMutation({ mutationFn: () => api.verifyBom(pkg) });
  const [sheetIdx, setSheetIdx] = React.useState(0);
  const sheets = bomQ.data?.sheets ?? [];
  const sheet = sheets[sheetIdx];

  if (bomQ.isPending) return <p className="text-body-sm text-ink-3">Загрузка…</p>;
  if (!sheet) return <p className="text-body-sm text-ink-2">{bomQ.data?.error || "Ведомости пока нет."}</p>;
  const result = verifyM.data;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        {sheets.map((s, i) => (
          <Button key={s.name} size="sm" variant={i === sheetIdx ? "primary" : "secondary"} onClick={() => setSheetIdx(i)}>
            {s.name} ({s.row_count})
          </Button>
        ))}
        <span className="flex-1" />
        {hasRole(user, "foreman") && (
          <Button size="sm" variant="quiet" loading={verifyM.isPending} onClick={() => verifyM.mutate()}>
            <ClipboardCheck aria-hidden="true" />
            Проверить формулы
          </Button>
        )}
      </div>
      {result && (
        <Notice
          tone={result.ok ? "ok" : "danger"}
          title={result.ok ? "Формулы в порядке" : `Ошибки в ведомости: ${result.errors.length}`}
        >
          {result.ok
            ? `Листов: ${result.checked_sheets.length}, живых сумм: ${result.sum_formula_count}.`
            : result.errors.join("; ")}
        </Notice>
      )}
      {verifyM.isError && (
        <Notice tone="danger" title="Проверка не выполнена">
          {verifyM.error.message}
        </Notice>
      )}
      <div className="max-h-115 overflow-auto rounded-md border border-line">
        <Table>
          <THead className="sticky top-0 bg-sunken">
            <TR>
              {sheet.headers.map((h, i) => (
                <TH key={i} className="whitespace-nowrap">
                  {h}
                </TH>
              ))}
            </TR>
          </THead>
          <TBody>
            {sheet.rows.map((row, ri) => (
              <TR key={ri}>
                {row.map((cell, ci) => (
                  <TD key={ci} className={cell.has_formula ? "bg-ok-tint" : undefined}>
                    {cell.display}
                  </TD>
                ))}
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
      <p className="text-body-sm text-ink-2">Подсвечены ячейки, которые считаются формулой.</p>
    </div>
  );
}

/** Archived builds shown in «Версии», newest first; the rest are counted. */
const SHOWN_ARCHIVED = 5;

function Versions({ pkg }: { pkg: PackageSummary }) {
  const diffQ = useQuery({ queryKey: ["rev-diff", pkg.pkg], queryFn: () => api.getRevisionDiff(pkg.pkg) });
  const diff = diffQ.data;
  return (
    <Panel title="Версии">
      <div className="overflow-x-auto">
        <Table>
          <THead>
            <TR>
              <TH>Версия</TH>
              <TH>Состояние</TH>
            </TR>
          </THead>
          <TBody>
            {pkg.current_version && (
              <TR>
                <TD>
                  <Num>{pkg.current_version}</Num>
                </TD>
                <TD>
                  <PackageState pkg={pkg} />
                </TD>
              </TR>
            )}
            {pkg.archived_versions.slice(0, SHOWN_ARCHIVED).map((v) => (
              <TR key={v}>
                <TD>
                  <Num>{v}</Num>
                </TD>
                <TD>
                  <Badge variant="neutral">В архиве</Badge>
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
      {pkg.archived_versions.length > SHOWN_ARCHIVED && (
        <p className="text-body-sm text-ink-2">
          Ещё в архиве: {pkg.archived_versions.length - SHOWN_ARCHIVED}.
        </p>
      )}
      {diff?.previous_version && (
        <section aria-label="Что изменилось" className="flex flex-col gap-3">
          <h3 className="text-h3 text-ink">
            Что изменилось: <Num>{diff.previous_version}</Num> → <Num>{diff.current_version}</Num>
          </h3>
          {diff.files.map((f) => (
            <div key={f.slot} className="rounded-md border border-line p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-label text-ink">{f.current_file}</span>
                <span className="text-body-sm text-ink-2">
                  листов: <Num>{f.previous_pages ?? "—"}</Num> → <Num>{f.current_pages}</Num>
                </span>
              </div>
              {f.added_lines.length > 0 && (
                <ul className="mt-2 text-body-sm text-ok-ink">
                  {f.added_lines.slice(0, 4).map((line, i) => (
                    <li key={i} className="truncate">
                      + {line}
                    </li>
                  ))}
                </ul>
              )}
              {f.removed_lines.length > 0 && (
                <ul className="mt-1 text-body-sm text-danger-ink">
                  {f.removed_lines.slice(0, 4).map((line, i) => (
                    <li key={i} className="truncate">
                      − {line}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </section>
      )}
    </Panel>
  );
}

function Approval({ pkg }: { pkg: PackageSummary }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const isGip = hasRole(user, "gip");
  const hasPdf = pkg.files.some((f) => f.extension === ".pdf");
  const [version, setVersion] = React.useState(pkg.current_version ?? "v1.0");
  const [open, setOpen] = React.useState(false);
  const [confirmed, setConfirmed] = React.useState(false);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["packages"] });
  const buildM = useMutation({ mutationFn: () => api.buildPackage(pkg.pkg, version), onSuccess: refresh });
  const current = pkg.current_version;
  const signed = current !== null && pkg.signed_version === current;
  const admitted = current !== null && pkg.admitted_version === current;
  const admitM = useMutation({
    mutationFn: () => api.admitPackage(pkg.pkg, { version: current ?? "", confirmed }),
    onSuccess: () => {
      setOpen(false);
      setConfirmed(false);
      refresh();
    },
  });

  return (
    <Panel title="Допуск и подпись">
      <p className="text-body-sm text-ink-2">
        До подписи снаружи на каждом листе стоит «Черновик — не для производства».
      </p>
      {signed ? (
        <OriginMark kind="signed">
          Подписан {pkg.signed_by.join(", ")} · <Num>{current}</Num>
        </OriginMark>
      ) : admitted ? (
        <>
          <OriginMark kind="admit">
            Допустил {pkg.admitted_by} · <Num>{current}</Num>
          </OriginMark>
          <p className="text-body-sm text-ink-2">
            Ждёт подписи: уйдёт проверяющим в пакете стадии, со страницы ворот.
          </p>
        </>
      ) : null}
      {isGip && (
        <>
          <Field label="Версия" htmlFor="pkg-version">
            <Input id="pkg-version" value={version} onChange={(e) => setVersion(e.target.value)} />
          </Field>
          <Button variant="secondary" block disabled={!hasPdf} loading={buildM.isPending} onClick={() => buildM.mutate()}>
            <Stamp aria-hidden="true" />
            Собрать черновик
          </Button>
          {!signed && !admitted && current && (
            <Button block disabled={!hasPdf} onClick={() => setOpen(true)}>
              Допустить версию {current} к подписи
            </Button>
          )}
        </>
      )}
      {buildM.isSuccess && (
        <Notice tone="ok" title="Черновик собран">
          Со штампом «Черновик» и QR-кодом.
        </Notice>
      )}
      {(buildM.error ?? admitM.error) && (
        <Notice tone="danger" title="Не получилось">
          {(buildM.error ?? admitM.error)?.message}
        </Notice>
      )}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Допустить «${pkg.title}» ${current ?? ""} к подписи?`}
        description="Нельзя отменить: версия войдёт в пакет стадии. Штамп «Черновик» снимет только подпись снаружи."
      >
        <div className="flex flex-col gap-4">
          <p className="text-body-sm text-ink-2">
            Допускает: <strong>{user?.name}</strong> ({user?.role_label}).
          </p>
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={confirmed} onCheckedChange={(v) => setConfirmed(v === true)} />
            <span>Я проверил чертежи, схемы и ведомость версии {current}.</span>
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Вернуться и проверить
            </Button>
            <Button disabled={!confirmed} loading={admitM.isPending} onClick={() => admitM.mutate()}>
              Допустить
            </Button>
          </div>
        </div>
      </Dialog>
    </Panel>
  );
}

function Facts({ pkg }: { pkg: PackageSummary }) {
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget });
  const row = budgetQ.data?.packages.find((b) => b.pkg === pkg.pkg);
  return (
    <Panel title="Факты">
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body-sm">
        <dt className="text-ink-2">Затраты по ведомости</dt>
        <dd className="text-right">
          <Num>{row ? formatUsd(row.total_usd) : "—"}</Num>
        </dd>
        {row && (
          <>
            <dt className="text-ink-2">Очередь 1</dt>
            <dd className="text-right">
              <Num>{formatUsd(row.phase1_usd)}</Num>
            </dd>
            <dt className="text-ink-2">Очередь 2</dt>
            <dd className="text-right">
              <Num>{formatUsd(row.phase2_usd)}</Num>
            </dd>
          </>
        )}
        <dt className="text-ink-2">Комплект</dt>
        <dd className="text-right">{pkg.completeness_pct} %</dd>
      </dl>
      {row && <AccuracyNote />}
      {row?.risk_note && <p className="text-body-sm text-ink-2">{row.risk_note}</p>}
      {pkg.qr_data_uri && pkg.current_version && (
        <div className="flex items-center gap-4">
          <img src={pkg.qr_data_uri} alt={`QR-код версии ${pkg.current_version}`} className="size-28 rounded-md border border-line" />
          <Link to={`/status/${pkg.pkg}/${pkg.current_version}`} className="text-body-sm text-brand underline">
            Что видит тот, кто сканирует лист
          </Link>
        </div>
      )}
    </Panel>
  );
}

/** The kind of a file in words people use: a table, else the format's own name (PDF, DXF). */
function fileKind(extension: string): string {
  const ext = extension.replace(".", "").toLowerCase();
  return ext === "xlsx" || ext === "xls" ? "Таблица" : ext.toUpperCase();
}
