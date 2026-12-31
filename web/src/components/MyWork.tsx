import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Eye, Sparkles, Upload } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { AtComputer } from "@/components/AtComputer";
import { ConfirmRelease } from "@/components/Releases";
import {
  Badge,
  Button,
  Card,
  Num,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  formatDay,
  formatUsd,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAsk } from "@/lib/ask";
import { hasRole, useAuth } from "@/lib/auth";
import { copyText } from "@/lib/utils";
import { useIsPhone } from "@/lib/useIsPhone";
import type {
  HandedAlbum,
  Purchase as PurchaseView,
  StartDecision,
  StartNextRelease,
  StartOwn,
  WorkSection,
} from "@/types/api";

const money = (usd: number) =>
  `${usd > 0 ? "+" : usd < 0 ? "−" : ""}${Math.abs(usd).toLocaleString("ru-RU")} USD`;
const amount = (n: number) => n.toLocaleString("ru-RU");

/** What a file given out is, by its kind. */
const FILE_IS: Record<string, string> = {
  xlsx: "таблица",
  dxf: "чертёж для AutoCAD, nanoCAD",
  pdf: "посмотреть листы",
};

const RETURN_STATE = {
  waiting: { tone: "attention", word: "ждёт решения ГИП" },
  applied: { tone: "ok", word: "внесён" },
  dismissed: { tone: "neutral", word: "оставлен без внесения" },
} as const;

/**
 * The top of «Мои дела» by what the person does on the object (work plan, step 9): the one
 * who leads a part takes its files and returns them, the one who leads the object decides on
 * what came back and admits a release, supply sees what to buy by the latest release.
 */
export function MyWork() {
  const startQ = useQuery({ queryKey: ["start"], queryFn: api.getStart });
  const own = startQ.data?.own ?? [];
  const filesQ = useQuery({ queryKey: ["work-files"], queryFn: api.getWorkFiles, enabled: own.length > 0 });
  const start = startQ.data;
  if (!start) return null;
  const given = new Map((filesQ.data?.sections ?? []).map((s) => [s.key, s]));
  return (
    <>
      {own
        .filter((part) => !part.stand_in)
        .map((part) => (
          <OwnPart key={part.key} part={part} files={given.get(part.key)} />
        ))}
      {own.some((part) => part.stand_in) && (
        <Card>
          <div className="p-6">
            <h2 className="text-h2 text-ink">Разделы: ведёте вы</h2>
            <p className="text-body-sm text-ink-2">
              За эти разделы в команде никто не отвечает. Возьмите файлы и верните правку сами или
              попросите её у ИИ-ГИП.{" "}
              <Link to="/help#work" className="text-brand hover:underline">
                Как работать с разделом
              </Link>
            </p>
          </div>
          {own
            .filter((part) => part.stand_in)
            .map((part) => (
              <PartRow key={part.key} part={part} files={given.get(part.key)} />
            ))}
        </Card>
      )}
      {start.decisions && start.next_release && (
        <Decisions waiting={start.decisions} next={start.next_release} />
      )}
      {start.purchase && <Purchase purchase={start.purchase} />}
    </>
  );
}

function Column({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-w-56 flex-1 border-t border-line p-6 md:border-l md:first:border-l-0">
      <h3 className="text-h3 text-ink">{title}</h3>
      {children}
    </div>
  );
}

const LIST = "mt-2 list-disc space-y-1 pl-5 text-body-sm text-ink";

/** The files of a part to take into one's own program. */
function PartFiles({ files }: { files?: WorkSection }) {
  return (
    <ul className="flex flex-col gap-1">
      {(files?.files ?? []).map((file) => (
        <li key={file.name} className="text-body-sm text-ink-2">
          <a
            href={file.url}
            className="inline-flex items-center gap-2 text-label text-brand hover:underline"
            {...(file.view ? { target: "_blank", rel: "noreferrer" } : { download: file.name })}
          >
            {file.view ? <Eye className="size-4" aria-hidden="true" /> : <Download className="size-4" aria-hidden="true" />}
            {file.name}
          </a>{" "}
          — {FILE_IS[file.name.split(".").pop() ?? ""] ?? "файл"}
        </li>
      ))}
    </ul>
  );
}

/** «Вернуть файл» of a part: the file is kept and compared, nothing is changed. */
function ReturnFile({ part, files, quiet }: { part: StartOwn; files: WorkSection; quiet?: boolean }) {
  const qc = useQueryClient();
  const { user } = useAuth();
  const returnM = useMutation({
    mutationFn: (sent: File[]) => api.returnWorkFiles(part.key, sent),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["start"] });
      void qc.invalidateQueries({ queryKey: ["work-files"] });
    },
  });
  return (
    <>
      <Button asChild variant={quiet ? "secondary" : "primary"} loading={returnM.isPending}>
        <label className="cursor-pointer">
          <Upload aria-hidden="true" />
          Вернуть файл
          <input
            type="file"
            accept={files.accepts.join(",")}
            multiple={files.several}
            className="sr-only"
            aria-label={`Вернуть файл: ${part.title}`}
            onChange={(e) => {
              const sent = Array.from(e.target.files ?? []);
              if (sent.length) returnM.mutate(sent);
              e.target.value = "";
            }}
          />
        </label>
      </Button>
      {returnM.isPending && (
        <span role="status" className="text-body-sm text-ink-2">
          Сравниваю с тем, что лежит в портале…
        </span>
      )}
      {returnM.isSuccess && (
        <span role="status" className="max-w-72 text-right text-body-sm text-ink-2">
          {hasRole(user, "gip")
            ? `Возврат № ${returnM.data.number} принят: разница — в блоке «Ждёт вашего решения».`
            : `Возврат № ${returnM.data.number} принят и ждёт решения ГИП.`}
        </span>
      )}
      {returnM.isError && (
        <span role="alert" className="max-w-72 text-right text-body-sm text-danger-ink">
          {returnM.error.message}
        </span>
      )}
    </>
  );
}

function AskAi() {
  const ask = useAsk();
  return (
    <Button variant="quiet" onClick={ask}>
      <Sparkles aria-hidden="true" />
      Попросить правку у ИИ-ГИП
    </Button>
  );
}

const returnedWord = (r: StartOwn["returned"][number]) =>
  `${r.draft ? "Черновик ИИ-ГИП" : "Возврат"} № ${r.number}`;

/** A part nobody of the team answers for, as a row for the one who leads the object. */
function PartRow({ part, files }: { part: StartOwn; files?: WorkSection }) {
  const last = part.returned[0];
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-t border-line p-6">
      <div className="min-w-56 flex-[2]">
        <h3 className="text-h3 text-ink">{part.title}</h3>
        <p className="text-body-sm text-ink-2">
          {part.size}
          {part.given_at ? `. Файлы выданы ${formatDay(part.given_at)}` : ""}
          {part.fresh === false ? ": с тех пор изменился дом или таблица" : ""}.
        </p>
        {last && (
          <p className="mt-1 text-body-sm text-ink">
            {returnedWord(last)}, {formatDay(last.at, true)} —{" "}
            <Badge variant={RETURN_STATE[last.state].tone}>{RETURN_STATE[last.state].word}</Badge>
          </p>
        )}
        <p className="mt-1 text-body-sm text-ink-2">
          {part.clashes_all.length === 0 ? (
            "Пересечений с другими разделами и домом нет."
          ) : (
            <Link to="/model?tab=files" className="text-brand hover:underline">
              Пересечений с другими разделами и домом: {part.clashes_all.length}
            </Link>
          )}
        </p>
      </div>
      <div className="min-w-56 flex-1">
        <PartFiles files={files} />
      </div>
      <span className="flex flex-col items-end gap-1">
        {files && files.accepts.length > 0 && <ReturnFile part={part} files={files} quiet />}
        <AskAi />
      </span>
    </div>
  );
}

function OwnPart({ part, files }: { part: StartOwn; files?: WorkSection }) {
  const [all, setAll] = useState(false);
  const given = part.given_at ? ` Файлы выданы ${formatDay(part.given_at)}` : "";
  const since =
    !given || part.fresh === null
      ? given && "."
      : part.fresh
        ? "; дом с тех пор не менялся."
        : ". С тех пор изменился дом или таблица: новые файлы появятся после пересборки.";
  const meets = all ? part.clashes_all : part.clashes;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 p-6">
        <div className="min-w-64 flex-1">
          <h2 className="text-h2 text-ink">Ваш раздел: {part.title}</h2>
          <p className="text-body-sm text-ink-2">
            {part.size}.{given}
            {since}
          </p>
        </div>
        <span className="flex flex-col items-end gap-1">
          {files && files.accepts.length > 0 && <ReturnFile part={part} files={files} />}
          <AskAi />
        </span>
      </div>
      <div className="flex flex-wrap">
        <Column title="Взять в работу">
          <div className="mt-2">
            <PartFiles files={files} />
          </div>
          <p className="mt-2 text-body-sm">
            <Link to="/help#work" className="text-label text-brand hover:underline">
              Как работать с разделом
            </Link>
            {" · "}
            <Link to="/standard" className="text-label text-brand hover:underline">
              Правила файлов
            </Link>
          </p>
        </Column>
        <Column title="Вы вернули">
          {part.returned.length === 0 ? (
            <p className="mt-2 text-body-sm text-ink-2">Вы ещё ничего не возвращали.</p>
          ) : (
            <ul className={LIST}>
              {part.returned.map((r) => (
                <li key={r.number}>
                  {returnedWord(r)}, {formatDay(r.at, true)} —{" "}
                  <Badge variant={RETURN_STATE[r.state].tone}>{RETURN_STATE[r.state].word}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Column>
        <Column title="Задевает ваш раздел">
          {part.clashes_all.length === 0 ? (
            <p className="mt-2 text-body-sm text-ink-2">Пересечений с другими разделами и домом нет.</p>
          ) : (
            <>
              <ul className={LIST}>
                {meets.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              {part.clashes_all.length > part.clashes.length && (
                <button
                  type="button"
                  className="mt-2 text-label text-brand hover:underline"
                  onClick={() => setAll(!all)}
                >
                  {all ? "Показать первые" : `Все пересечения: ${part.clashes_all.length}`}
                </button>
              )}
            </>
          )}
        </Column>
      </div>
    </Card>
  );
}

function Decisions({ waiting, next }: { waiting: StartDecision[]; next: StartNextRelease }) {
  const phone = useIsPhone();
  const [asking, setAsking] = useState(false);
  const since =
    next.previous === null
      ? next.packages.length > 0
        ? `Выпусков ещё нет. В первый войдут: ${next.packages.join(" · ")}.`
        : "Выпусков ещё нет. В первый войдут дом, таблицы разделов и файлы для работы; пакетов пока нет."
      : next.changed.length > 0
        ? `С выпуска ${next.previous} изменились: ${next.changed.join(", ")}.`
        : `С выпуска ${next.previous} ничего не изменилось.`;
  const meets =
    next.clashes === null
      ? "Таблицы разделов сейчас не считаются: пересечения не проверены."
      : next.clashes === 0
        ? "Пересечений разделов нет."
        : `Пересечений разделов: ${next.clashes}.`;
  return (
    <Card>
      <div className="p-6">
        <h2 className="text-h2 text-ink">Ждёт вашего решения</h2>
        <p className="text-body-sm text-ink-2">Возвращённые файлы и то, что накопилось к выпуску.</p>
      </div>
      {waiting.length === 0 && (
        <div className="border-t border-line p-6">
          <p className="text-body-sm text-ink-2">
            Возвращённых файлов нет. Файлы разделов и дома выдаются в «Модель» → «Файлы для работы».
          </p>
        </div>
      )}
      {waiting.map((came) => (
        <DecisionRow key={`${came.section}-${came.number}`} came={came} />
      ))}
      <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-t border-line p-6">
        <div className="min-w-64 flex-[2]">
          <h3 className="text-h3 text-ink">К выпуску {next.number}</h3>
          <p className="mt-1 text-body-sm text-ink-2">
            {since} {meets}
          </p>
        </div>
        {phone ? (
          <AtComputer
            what="Допуск выпуска"
            why="Выпуск нельзя изменить: сверьте версии и пересечения на большом экране."
          />
        ) : (
          <Button variant="secondary" onClick={() => setAsking(true)}>
            Допустить выпуск
          </Button>
        )}
      </div>
      {asking && <ConfirmRelease onClose={() => setAsking(false)} />}
    </Card>
  );
}

function DecisionRow({ came }: { came: StartDecision }) {
  const navigate = useNavigate();
  const checkM = useMutation({
    mutationFn: () => api.instructAi({ key: "return_check" }),
    onSuccess: (task) => navigate(`/tasks/${task.id}`),
  });
  const { check } = came;
  const answered = check && !["inputs", "work"].includes(check.state);
  return (
    <div className="flex flex-wrap items-start gap-x-8 gap-y-3 border-t border-line p-6">
      <div className="min-w-64 flex-[2]">
        <h3 className="text-h3 text-ink">
          {came.title}: возврат № {came.number} от {came.by}
        </h3>
        <p className="mt-1 text-body-sm text-ink-2">
          {formatDay(came.at, true)} · {came.summary.join(" · ")}
        </p>
        {check && (
          <p className="mt-1 text-body-sm text-ink-2">
            {answered ? `ИИ-ГИП проверил: «${check.excerpt}»` : "ИИ-ГИП проверяет этот возврат."}
          </p>
        )}
        {checkM.isError && (
          <p role="alert" className="mt-1 text-body-sm text-danger-ink">
            {checkM.error.message}
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <Link to="/model?tab=files">Посмотреть разницу</Link>
        </Button>
        {came.section !== "base" &&
          came.section !== "object" &&
          (check ? (
            <Button asChild variant="secondary">
              <Link to={`/tasks/${check.task}`}>Проверка ИИ-ГИП</Link>
            </Button>
          ) : (
            <Button variant="secondary" loading={checkM.isPending} onClick={() => checkM.mutate()}>
              Проверка ИИ-ГИП
            </Button>
          ))}
      </div>
    </div>
  );
}

function Purchase({ purchase }: { purchase: PurchaseView }) {
  const { user } = useAuth();
  if (purchase.number === null) {
    return (
      <Card className="p-6">
        <h2 className="text-h2 text-ink">Закупка</h2>
        <p className="text-body-sm text-ink-2">
          Выпусков ещё нет. Список закупки появится после первого выпуска.
        </p>
      </Card>
    );
  }
  const { number, previous, packages = [], changed = [], handed = [] } = purchase;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 p-6">
        <div className="min-w-64 flex-1">
          <h2 className="text-h2 text-ink">Закупка по выпуску {number}</h2>
          <p className="text-body-sm text-ink-2">
            Строки ведомостей пакетов из выпуска. Цены — оценка, пока нет счетов.
          </p>
        </div>
        {/* The main button of the one who leads the object is the decision above. */}
        <Button asChild variant={hasRole(user, "gip") ? "secondary" : "primary"}>
          <a href="/api/purchase/xlsx" download>
            <Download aria-hidden="true" />
            Скачать список закупки, XLSX
          </a>
        </Button>
      </div>
      <div className="flex flex-wrap">
        <div className="min-w-72 flex-1 border-t border-line p-6">
          <Table>
            <THead>
              <TR>
                <TH>Пакет</TH>
                <TH className="text-right">Строк</TH>
                <TH className="text-right">Сумма</TH>
              </TR>
            </THead>
            <TBody>
              {packages.map((p) => (
                <TR key={p.key}>
                  <TD>
                    {p.title} {p.version}
                  </TD>
                  <TD className="text-right">
                    <Num>{p.lines}</Num>
                  </TD>
                  <TD className="text-right">
                    <Num>{formatUsd(p.money)}</Num>
                  </TD>
                </TR>
              ))}
              <TR>
                <TD className="font-semibold">Всего</TD>
                <TD className="text-right">
                  <Num>{packages.reduce((n, p) => n + p.lines, 0)}</Num>
                </TD>
                <TD className="text-right">
                  <Num className="font-semibold">{formatUsd(purchase.money ?? 0)}</Num>
                </TD>
              </TR>
            </TBody>
          </Table>
        </div>
        <div className="min-w-72 flex-1 space-y-6 border-t border-line p-6 md:border-l">
          {previous != null && (
            <div>
              <h3 className="text-h3 text-ink">Что изменилось в закупке с выпуска {previous}</h3>
              {changed.length === 0 ? (
                <p className="mt-2 text-body-sm text-ink-2">Ничего: строки те же.</p>
              ) : (
                <ul className={LIST}>
                  {changed.map((line) => (
                    <li key={`${line.package}-${line.name}`}>
                      {line.package}: {line.name} — {amount(line.was)} → {amount(line.now)}, {money(line.money)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <div>
            <h3 className="text-h3 text-ink">Кому что отдано</h3>
            <ul className={LIST}>
              {handed.map((album) => (
                <HandedRow key={album.key} album={album} />
              ))}
            </ul>
          </div>
        </div>
      </div>
    </Card>
  );
}

function HandedRow({ album }: { album: HandedAlbum }) {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: ["start"] });
  const markM = useMutation({ mutationFn: () => api.markHanded(album.key, album.release), onSuccess: done });
  const unmarkM = useMutation({
    mutationFn: () => api.unmarkHanded(album.key, album.handed?.release ?? album.release),
    onSuccess: done,
  });
  const { handed } = album;
  const act = "text-label text-brand hover:underline disabled:text-ink-2";
  return (
    <li>
      <a
        href={`/api/releases/${album.release}/album/${album.key}`}
        target="_blank"
        rel="noreferrer"
        className="text-brand hover:underline"
      >
        {album.title}
      </a>
      {handed && !album.newer ? (
        <>
          , выпуск {handed.release}, отдан {formatDay(handed.at)}
          {handed.release < album.release && ` · в выпуске ${album.release} альбом тот же`} ·{" "}
          <button type="button" className={act} disabled={unmarkM.isPending} onClick={() => unmarkM.mutate()}>
            снять отметку
          </button>
        </>
      ) : (
        <>
          {handed ? (
            <>
              : отдан выпуск {handed.release}, {formatDay(handed.at)} <Badge variant="attention">есть выпуск новее</Badge>
            </>
          ) : (
            <>, выпуск {album.release} · не отдан</>
          )}{" "}
          ·{" "}
          <button type="button" className={act} disabled={markM.isPending} onClick={() => markM.mutate()}>
            отметить «отдан»{handed ? ` выпуск ${album.release}` : ""}
          </button>
        </>
      )}
      {(markM.isError || unmarkM.isError) && (
        <span role="alert" className="block text-danger-ink">
          {(markM.error ?? unmarkM.error)?.message}
        </span>
      )}
      {handed && album.link && <HandedLink album={album.key} link={album.link} />}
    </li>
  );
}

/** The link an outside person opens the handed album by on a phone, without signing in. */
function HandedLink({ album, link }: { album: string; link: NonNullable<HandedAlbum["link"]> }) {
  const qc = useQueryClient();
  const [copied, setCopied] = useState<boolean | null>(null);
  const [code, setCode] = useState(false);
  const [asking, setAsking] = useState(false);
  const renewM = useMutation({
    mutationFn: () => api.renewHandedLink(album),
    onSuccess: () => {
      setAsking(false);
      setCopied(null);
      void qc.invalidateQueries({ queryKey: ["start"] });
    },
  });
  const act = "text-label text-brand hover:underline disabled:text-ink-2";
  return (
    <span className="mt-1 block text-ink-2">
      Ссылка для телефона:{" "}
      <button type="button" className={act} onClick={() => void copyText(link.url).then(setCopied)}>
        {copied ? "скопирована" : "скопировать"}
      </button>{" "}
      ·{" "}
      <button type="button" className={act} aria-expanded={code} onClick={() => setCode(!code)}>
        {code ? "скрыть код" : "показать код для камеры"}
      </button>{" "}
      ·{" "}
      <button type="button" className={act} onClick={() => setAsking(true)}>
        сменить ссылку
      </button>{" "}
      · {link.opened_at ? `открывали ${formatDay(link.opened_at, true)}` : "ещё не открывали"}
      {(copied === false || code) && <span className="block break-all text-ink">{link.url}</span>}
      {code && (
        <img
          src={`/api/handed/${album}/code?${link.path.slice(-6)}`}
          alt="Код ссылки для камеры телефона"
          className="mt-2 size-40"
        />
      )}
      {asking && (
        <span className="mt-1 block text-ink">
          Прежняя ссылка перестанет открываться.{" "}
          <button type="button" className={act} disabled={renewM.isPending} onClick={() => renewM.mutate()}>
            Сменить
          </button>{" "}
          ·{" "}
          <button type="button" className={act} onClick={() => setAsking(false)}>
            Не менять
          </button>
        </span>
      )}
      {renewM.isError && (
        <span role="alert" className="block text-danger-ink">
          {renewM.error.message}
        </span>
      )}
    </span>
  );
}
