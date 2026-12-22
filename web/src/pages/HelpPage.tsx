import { useQuery } from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import { Button, Panel } from "@/components/ui";
import { api } from "@/lib/api";

/** «Как это устроено»: the rules of work on the object, taken off the working screens (plan Ш2). */
export function HelpPage() {
  const stageQ = useQuery({
    queryKey: ["object-stage"],
    queryFn: api.getObjectStage,
  });
  const stages = stageQ.data?.stages ?? [];
  const { hash } = useLocation();
  // A link with a card's id opens this page at that card.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash]);
  // Stage names come from the object template, never from code.
  const span =
    stages.length > 1
      ? `У объекта ${stages.length} стадий: первая — «${stages[0].name}», последняя — «${stages[stages.length - 1].name}».`
      : "Объект проходит стадии одну за другой.";

  return (
    <>
      <PageHeader
        title="Как это устроено"
        sub="Правила работы на объекте. На рабочих экранах их нет, чтобы не мешать работе."
      />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-6">
          <Help title="Стадии и ворота">
            <p>
              {span} Из стадии выходят через ворота: условия проверяет расчёт, итог подписывает внешняя
              сторона.
            </p>
            <p>
              Отправленный пакет заморожен. Изменится документ — пакет станет «Устарел», и подписывать нужно
              новую версию.
            </p>
          </Help>
          <Help title="Задание">
            <p>
              Любая работа — задание из восьми шагов: задание, исходные, работа, результат, расчёт, проверка,
              пакет, подпись.
            </p>
            <p>
              Внутри фирмы результат допускают. Свой результат не допускают, если в команде есть кто-то ещё.
            </p>
          </Help>
          <Help title="Кто допускает и кто подписывает">
            <p>
              «Допущено» — решение внутри фирмы. «Подписано» и «Утверждено» — только после подписи снаружи:
              заказчика, независимого контроля, экспертизы или органа.
            </p>
            <p>Узлы конструкций, газа и электробезопасности подписывает инженер с правом подписи.</p>
          </Help>
          <Help title="Шаблон объекта">
            <p>
              Стадии, ворота, задания, нормы и постоянные поручения объекта записаны в файле шаблона. Его
              правят как данные, портал читает правку сам.
            </p>
            <p>
              Правку с ошибкой портал не принимает и работает по прежней версии. ГИП видит причину над
              страницей, пока файл не исправлен.
            </p>
          </Help>
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Help title="Когда человека нет">
            <p>
              Отсутствие человека работу не останавливает. За сторону, за которой в команде никого нет, решает
              ГИП. В истории так и записано: «за сторону: человека нет».
            </p>
          </Help>
          <Help title="ИИ-ГИП">
            <p>Готовит черновики, сверки и сводки по поручению. Результат допускает тот, кто поручил.</p>
            <p>
              Не меняет модель, документы и деньги сам, не подписывает за инженера и не пишет от вашего имени.
            </p>
          </Help>
          <Help title="Кто не работает в портале">
            <p>
              Такой участник остаётся в команде. Его ответы вносит уполномоченный: с пометкой, чьё это, кто
              внёс и как получено.
            </p>
          </Help>
          <Help title="В чём работать" id="model-at-home">
            <p>
              Каждый работает в своей программе. Портал принимает файлы, хранит версии, показывает разницу и
              собирает листы и альбом.
            </p>
            <p>
              Редактор Pascal остался на сервере отдельным инструментом: тот же адрес, что у портала, порт
              8444, вход тот же. Портал из него ничего не берёт.
            </p>
          </Help>
          <Help title="Чей ход">
            <p>
              Ход по замечанию и заданию передают только стороне, за которой есть человек. Ход у вас — дело в
              «Моих делах».
            </p>
          </Help>
        </div>
      </div>
    </>
  );
}

function Help({ title, id, children }: { title: string; id?: string; children: React.ReactNode }) {
  return (
    <div id={id} className="scroll-mt-24">
      <Panel title={title}>
        <div className="flex flex-col gap-3 text-body text-ink">{children}</div>
      </Panel>
    </div>
  );
}

/** The quiet link from a working screen to «Как это устроено». */
export function HelpLink() {
  return (
    <div className="flex justify-end">
      <Button asChild variant="quiet" size="sm">
        <Link to="/help">
          <BookOpen aria-hidden="true" />
          Как это устроено
        </Link>
      </Button>
    </div>
  );
}
