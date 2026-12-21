import { useQuery } from "@tanstack/react-query";
import { BookOpen } from "lucide-react";
import { Link } from "react-router-dom";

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

function Help({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Panel title={title}>
      <div className="flex flex-col gap-3 text-body text-ink">{children}</div>
    </Panel>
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
