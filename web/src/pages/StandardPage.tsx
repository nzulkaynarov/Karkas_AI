import { useQuery } from "@tanstack/react-query";
import { BookOpen, Download, Eye } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import { Button, Card, Notice, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import type { WorkSection } from "@/types/api";

/** What each column of a table of points holds; a column with no line here is still named. */
const COLUMNS: Record<string, string> = {
  номер: "Не менять. У новой точки пусто: номер даст портал.",
  помещение: "Как в плане дома.",
  прибор: "Из списка на листе «Каталог».",
  где: "Север, юг, запад, восток, потолок или пол.",
  вдоль: "Миллиметры вдоль стены от угла. На потолке и на полу — от западной стены.",
  поперёк: "Только на потолке и на полу: миллиметры от северной стены.",
  высота: "Миллиметры от чистого пола.",
  линия: "Из списка на листе «Линии».",
  клавиша: "У светильника: какая клавиша его включает.",
  длина: "Для трека, ленты, ванны, радиатора: вся длина.",
  поворот: "На потолке: 0 — с запада на восток, 90 — с севера на юг.",
  x: "Место на чертеже. Править не нужно: портал возьмёт его с чертежа или посчитает по стене.",
  y: "То же, что x.",
  примечание: "Что питает точка или модель прибора.",
};

const STEPS: readonly [string, string][] = [
  ["Взять", "Скачайте файлы своей части. В них записана версия, с которой вы начали."],
  [
    "Работать",
    "В своей программе: AutoCAD, nanoCAD, FreeCAD, SketchUp, Excel. Портал ничего не просит установить.",
  ],
  ["Вернуть", "Загрузите изменённые файлы. Портал покажет «было → стало» и сам ничего не запишет."],
  [
    "Решение ГИП",
    "ГИП вносит правку или оставляет. Листы, ведомость и пакет подрядчику портал переделывает сам.",
  ],
];

/**
 * «Стандарт пакета»: the rules by which the object's files are taken into a person's own
 * program and returned. The parts, their files and layers come from the same list as «Файлы
 * для работы»; the rules are what the portal's checks already do.
 */
export function StandardPage() {
  const filesQ = useQuery({ queryKey: ["work-files"], queryFn: api.getWorkFiles });
  // the standard is told by the parts of the house; an object's sections follow the same rules
  const parts = (filesQ.data?.sections ?? []).filter((part) => !part.object);
  const base = filesQ.data?.base_layers ?? [];
  const columns = filesQ.data?.columns ?? [];
  const drawn = parts.filter((p) => p.layers.length > 0);
  const first = drawn[0];

  return (
    <>
      <PageHeader
        title="Стандарт пакета"
        sub="По каким правилам файлы объекта берут в работу и возвращают. Читается один раз, перед первой работой."
        actions={
          <Button asChild variant="secondary">
            <Link to="/model?tab=files">К файлам для работы</Link>
          </Button>
        }
      />
      <div className="flex flex-col gap-6">
        <Card>
          <h2 className="p-6 text-h2 text-ink">Как идёт работа</h2>
          <ol className="flex flex-wrap border-t border-line">
            {STEPS.map(([title, text], i) => (
              <li
                key={title}
                className="flex min-w-56 flex-1 flex-col gap-2 p-6"
              >
                <h3 className="flex items-center gap-2 text-h3 text-ink">
                  <span
                    aria-hidden="true"
                    className="inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-brand-deep text-label text-on-brand"
                  >
                    {i + 1}
                  </span>
                  {title}
                </h3>
                <p className="text-body-sm text-ink">{text}</p>
              </li>
            ))}
          </ol>
        </Card>

        <Card>
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 p-6">
            <h2 className="text-h2 text-ink">Из чего состоит пакет</h2>
            <span className="text-body-sm text-ink-2">
              У каждой части один ведущий. Чужую часть не правят: о ней пишут замечание.
            </span>
          </div>
          {filesQ.isError && (
            <div className="border-t border-line p-6">
              <Notice tone="danger" title="Не удалось получить список частей">
                {filesQ.error.message}
              </Notice>
            </div>
          )}
          <div
            aria-hidden="true"
            className={`${GRID} hidden border-t border-line px-6 py-3 text-caption text-ink-3 wide:grid`}
          >
            <span>Часть</span>
            <span>Кто ведёт</span>
            <span>Берут в работу</span>
            <span>Возвращают</span>
            <span>Портал делает сам</span>
          </div>
          {parts.map((part) => (
            <PartRow key={part.key} part={part} />
          ))}
        </Card>

        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Rules title="Одно для всех файлов">
            <li>Размеры в миллиметрах.</li>
            <li>Север вверху. X растёт на восток, Y — на север.</li>
            <li>
              Ноль там же, где в модели дома: файлы разных частей ложатся друг на друга без подгонки.
            </li>
            <li>Высота — от чистого пола своей комнаты.</li>
            <li>
              «Вдоль стены» — от западного угла для северной и южной стены, от северного — для западной и
              восточной.
            </li>
            <li>Комната называется так же, как в плане дома.</li>
          </Rules>
          <Rules
            title="Что портал проверяет при возврате"
            foot="Что не прошло, названо построчно и не вносится. Остальное вносится."
          >
            <li>Файл читается, первая строка таблицы на месте.</li>
            <li>Номера точек прежние, у новых точек номера нет.</li>
            <li>Точка стоит у стены своей комнаты, не в окне и не в двери.</li>
            <li>Прибор и линия есть в списках.</li>
            <li>
              Не появилось ли пересечение с другой частью: розетка за радиатором, у воды, на выводе трубы,
              выше потолка.
            </li>
            <li>Не менялся ли дом с тех пор, как файл был взят.</li>
          </Rules>
        </div>

        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Panel title="Таблица точек" meta={<Meta>Одна строка — одна точка</Meta>}>
            <dl className="grid grid-cols-[auto_1fr]">
              {columns.map((name) => (
                <Fragment key={name}>
                  <dt className="border-t border-line py-2 pr-4">
                    <Name>{name}</Name>
                  </dt>
                  <dd className="border-t border-line py-2 text-body-sm text-ink">{COLUMNS[name] ?? ""}</dd>
                </Fragment>
              ))}
            </dl>
            <div className="text-body-sm text-ink-2">
              Убрать точку — удалить строку. Номера остальных не меняются.
            </div>
          </Panel>
          <Rules title="Чертёж DXF" meta="План дома и точки части поверх него">
            <li>
              Слои дома {names(base)} — подложка, их не трогают.
            </li>
            {drawn.map((part) => (
              <li key={part.key}>
                Слои части «{part.title}»: {names(part.layers)}.
              </li>
            ))}
            <li>
              Каждая точка — блок. Имя блока начинается с букв части и номера точки
              {first ? (
                <>
                  : <Name>{first.layers[0].split("_")[0]}_017 Розетка мест 2 - Кухня</Name>
                </>
              ) : null}
              .
            </li>
            <li>Блок можно двигать. Имя менять нельзя.</li>
            <li>Скопировали блок — добавьте строку в таблицу: у копии свой номер.</li>
            <li>Передвинули на чертеже — таблицу править не нужно.</li>
            <li>Номер нарисован линиями: текст в SketchUp пропадает.</li>
          </Rules>
        </div>

        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Rules title="Дом и участок">
            <li>Дом ведёт один автор. Правки возвращаются выгрузкой IFC.</li>
            <li>Имена и типы предметов не менять: по ним портал узнаёт стену, дверь, окно.</li>
            <li>Дом целиком не двигать и не поворачивать.</li>
            <li>
              Новому предмету дать имя. Фигуру человека и размерные линии SketchUp добавляет сам: портал их
              пропускает.
            </li>
            <li>В дом правка попадает только по слову владельца.</li>
          </Rules>
          <Rules title="Выпуск и альбом" foot="Выпуски — в «Документы» → «Выпуски».">
            <li>
              Когда части сошлись, ГИП допускает выпуск: портал запоминает все файлы такими, какие они есть в
              этот момент.
            </li>
            <li>Альбом заказчику и альбомы подрядчикам делаются из выпуска, а не из работы в ходу.</li>
            <li>Закупка считается по ведомостям выпуска.</li>
          </Rules>
        </div>
      </div>
    </>
  );
}

const GRID = "wide:grid-cols-[1.1fr_1.2fr_2.4fr_1.2fr_1.8fr] gap-x-6";

function PartRow({ part }: { part: WorkSection }) {
  return (
    <div className={`${GRID} grid gap-y-2 border-t border-line p-6 wide:items-start wide:py-4`}>
      <h3 className="text-label text-ink">{part.title}</h3>
      <Cell label="Кто ведёт">{part.leads}</Cell>
      <Cell label="Берут в работу">
        {part.files.length === 0 ? (
          part.note
        ) : (
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {part.files.map((file) => (
              <li key={file.name}>
                <a
                  href={file.url}
                  className="inline-flex items-center gap-1.5 text-label text-brand hover:underline"
                  {...(file.view ? { target: "_blank", rel: "noreferrer" } : { download: file.name })}
                >
                  {file.view ? (
                    <Eye className="size-4" aria-hidden="true" />
                  ) : (
                    <Download className="size-4" aria-hidden="true" />
                  )}
                  {file.name}
                </a>
              </li>
            ))}
          </ul>
        )}
      </Cell>
      <Cell label="Возвращают">{part.returns}</Cell>
      <Cell label="Портал делает сам">{part.makes}</Cell>
    </div>
  );
}

/** A cell of the parts' list: on a narrow screen it carries its column's name. */
function Cell({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0 text-body-sm text-ink">
      <span className="text-caption text-ink-3 wide:hidden">{label}: </span>
      {children}
    </div>
  );
}

function Rules({
  title,
  meta,
  foot,
  children,
}: {
  title: string;
  meta?: string;
  foot?: string;
  children: ReactNode;
}) {
  return (
    <Panel title={title} meta={meta ? <Meta>{meta}</Meta> : undefined}>
      <ul className="flex list-disc flex-col gap-1.5 pl-5 text-body-sm text-ink">{children}</ul>
      {foot && <div className="text-body-sm text-ink-2">{foot}</div>}
    </Panel>
  );
}

function Meta({ children }: { children: ReactNode }) {
  return <span className="text-body-sm text-ink-2">{children}</span>;
}

/** A name a person types or sees in a file: a column, a layer, a block. */
function Name({ children }: { children: ReactNode }) {
  return <code className="rounded bg-sunken px-1.5 py-0.5 font-mono text-caption text-ink">{children}</code>;
}

function names(list: string[]): ReactNode {
  return list.map((name, i) => (
    <span key={name}>
      {i > 0 && ", "}
      <Name>{name}</Name>
    </span>
  ));
}

/** The quiet link from a working screen to the page of the standard. */
export function StandardLink() {
  return (
    <Button asChild variant="quiet" size="sm">
      <Link to="/standard">
        <BookOpen aria-hidden="true" />
        Стандарт пакета: правила файлов
      </Link>
    </Button>
  );
}
