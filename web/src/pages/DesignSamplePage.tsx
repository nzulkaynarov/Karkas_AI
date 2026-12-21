// The sample page of the design code (package 2.1): every component in its states, in the
// «Рабочее место» layout. It is what the Playwright snapshot compares with the mockups.
import { Box, CalendarCheck, FolderCheck, ListChecks, MessageSquareWarning, Users } from "lucide-react";
import { useState } from "react";

import { CabinetLayout, WorkspaceLayout, type NavItem } from "@/components/layout";
import {
  AI_NAME,
  Badge,
  BeforeAfter,
  Button,
  Checkbox,
  Dialog,
  Field,
  FileRow,
  Input,
  KeyFigure,
  Label,
  Notice,
  Num,
  OriginMark,
  Panel,
  Person,
  PhotoSlot,
  Progress,
  RuleRow,
  Select,
  Sheet,
  StageBar,
  STEPS,
  Table,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Textarea,
  YourTurn,
} from "@/components/ui";

const SECTIONS: NavItem[] = [
  { to: "/design", label: "Обзор", icon: CalendarCheck },
  { to: "/design/tasks", label: "Задания", icon: ListChecks, count: 2 },
  { to: "/design/model", label: "Модель", icon: Box },
  { to: "/design/docs", label: "Документы", icon: FolderCheck },
  { to: "/design/issues", label: "Замечания", icon: MessageSquareWarning, count: 3 },
  { to: "/design/team", label: "Команда", icon: Users },
];

export function DesignSamplePage() {
  const [sheet, setSheet] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [cabinet, setCabinet] = useState(false);

  if (cabinet)
    return (
      <CabinetLayout
        title="Дом в Янгибазаре"
        action={
          <Button block onClick={() => setCabinet(false)}>
            Вернуться к рабочему месту
          </Button>
        }
      >
        <h1 className="text-display">Проект готов к показу</h1>
        <PhotoSlot label="Вид с улицы" ratio="16 / 9" />
        <p className="text-body text-ink-2">Макет «Кабинет»: одна колонка, одно главное действие.</p>
      </CabinetLayout>
    );

  return (
    <WorkspaceLayout
      object={{ code: "KRK-001", name: "Янгибазар, Старый дом" }}
      sections={SECTIONS}
      ai={{ to: "/design/ai", waiting: 3 }}
      user={{ name: "Алишер Юсупов", role: "Ведёт объект" }}
      onAsk={() => setSheet(true)}
    >
      <div className="flex flex-col gap-8">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-h1">Образец дизайн-кода</h1>
          <YourTurn />
          <span className="flex-1" />
          <Button variant="secondary" onClick={() => setCabinet(true)}>
            Макет «Кабинет»
          </Button>
        </div>

        <Panel title="Стадии объекта и шаги задания">
          <StageBar current={2} start={0} names={["Первая", "Вторая", "Третья", "Четвёртая"]} />
          <StageBar current={3} names={STEPS} label="Шаги задания" />
        </Panel>

        <Panel title="Правило: расчёт проверяет, ИИ-ГИП предлагает, человек решает">
          <div className="flex flex-wrap gap-2">
            <OriginMark kind="code" />
            <OriginMark kind="ai" />
            <OriginMark kind="admit">Допустил: Алишер Ю.</OriginMark>
            <OriginMark kind="proxy" />
          </div>
          <RuleRow
            code={["ok", "Проём О8 помещается: 1360 × 1420"]}
            ai={["ok", "Предложил поднять низ до 1000"]}
            human={["wait", "Ждёт решения ведущего"]}
          />
          <BeforeAfter what="низ проёма О8" before="900 мм" after="1000 мм" />
        </Panel>

        <Panel title="Кнопки и состояния">
          <div className="flex flex-wrap gap-3">
            <Button onClick={() => setDialog(true)}>Отправить на подпись</Button>
            <Button variant="secondary">Обычная</Button>
            <Button variant="quiet">Тихая</Button>
            <Button variant="danger" onClick={() => setDialog(true)}>
              Удалить
            </Button>
            <Button disabled>Недоступна</Button>
            <Button size="sm" variant="secondary">
              В строке таблицы
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge variant="attention">Черновик</Badge>
            <Badge variant="attention">Устарел</Badge>
            <Badge variant="ok">Подписан</Badge>
            <Badge variant="danger">Просрочено</Badge>
            <Badge variant="info">В работе</Badge>
            <Badge>Не начат</Badge>
          </div>
          <Notice tone="attention" title="Пакет устарел">
            Модель изменилась после выпуска. Пересоберите пакет перед отправкой.
          </Notice>
          <Notice tone="danger" title="Нужна подпись инженера">
            Узел заземления нельзя допустить без подписи инженера.
          </Notice>
        </Panel>

        <div className="grid gap-6 md:grid-cols-3">
          <Panel>
            <KeyFigure label="Смета с резервом" value="$42 456,96" hint="Расчёт по ведомостям" />
          </Panel>
          <Panel>
            <KeyFigure label="Проёмов замерено" value="17 / 20" />
          </Panel>
          <Panel>
            <Progress value={64} label="Пересборка дома" />
          </Panel>
        </div>

        <Panel title="Таблица и вкладки">
          <Tabs defaultValue="open">
            <TabsList>
              <TabsTrigger value="open">Открытые</TabsTrigger>
              <TabsTrigger value="mine">Ждут вас</TabsTrigger>
              <TabsTrigger value="done">Закрытые</TabsTrigger>
            </TabsList>
            <TabsContent value="open" className="pt-4">
              <Table>
                <THead>
                  <TR>
                    <TH>Марка</TH>
                    <TH>Что</TH>
                    <TH>Состояние</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  <TR>
                    <TD>
                      <Num>О8</Num>
                    </TD>
                    <TD>Поднять низ окна в кухне</TD>
                    <TD>
                      <YourTurn />
                    </TD>
                    <TD>
                      <Button size="sm" variant="secondary">
                        Открыть
                      </Button>
                    </TD>
                  </TR>
                  <TR>
                    <TD>
                      <Num>Д6</Num>
                    </TD>
                    <TD>Дверь в санузел 700 мм</TD>
                    <TD>
                      <Badge variant="info">В работе</Badge>
                    </TD>
                    <TD />
                  </TR>
                </TBody>
              </Table>
            </TabsContent>
            <TabsContent value="mine" className="pt-4 text-body text-ink-2">
              Здесь только записи, где ход ваш.
            </TabsContent>
            <TabsContent value="done" className="pt-4 text-body text-ink-2">
              Закрытые замечания.
            </TabsContent>
          </Tabs>
        </Panel>

        <div className="grid gap-6 md:grid-cols-2">
          <Panel title="Поля">
            <Field label="Название" htmlFor="s-name" hint="Коротко, как скажете на объекте">
              <Input id="s-name" defaultValue="Окно в кухне" />
            </Field>
            <Field label="Раздел" htmlFor="s-sec">
              <Select id="s-sec" defaultValue="arch">
                <option value="arch">Архитектура</option>
                <option value="el">Электрика</option>
              </Select>
            </Field>
            <Field label="Что не так" htmlFor="s-text" error="Опишите замечание">
              <Textarea id="s-text" aria-invalid />
            </Field>
            <div className="flex items-center gap-3">
              <Checkbox id="s-cb" defaultChecked />
              <Label htmlFor="s-cb">Сообщить исполнителю</Label>
            </div>
          </Panel>
          <Panel title="Люди и файлы">
            <Person name={AI_NAME} role="Готовит черновики и сводки" />
            <Person name="Рустам Каримов" role="Прораб" right={<YourTurn />} />
            <Person name="ООО «Металл-Цех»" role="Исполнитель · металл" right={<OriginMark kind="proxy" />} />
            <div>
              <FileRow name="Чертежи, электрика" meta={<Num>v1.3 · 2,4 МБ</Num>} right={<Badge variant="attention">Черновик</Badge>} />
              <FileRow name="Ведомость материалов" meta={<Num>v1.3 · 48 КБ</Num>} right={<OriginMark kind="code" />} />
            </div>
            <PhotoSlot label="Фото с объекта" />
          </Panel>
        </div>
      </div>

      <Sheet open={sheet} onClose={() => setSheet(false)} title={`Поручить ${AI_NAME}`} description="Боковая панель: запись не уводит со страницы">
        <Field label="Поручение" htmlFor="s-ask">
          <Textarea id="s-ask" defaultValue="Сверь смету с ведомостями после правки О8" />
        </Field>
        <div className="mt-4">
          <Button onClick={() => setSheet(false)}>Поручить</Button>
        </div>
      </Sheet>
      <Dialog open={dialog} onClose={() => setDialog(false)} title="Отправить пакет на подпись?" description="Нельзя отменить: версия пакета замораживается.">
        <div className="flex flex-wrap justify-end gap-3">
          <Button variant="secondary" onClick={() => setDialog(false)}>
            Отмена
          </Button>
          <Button onClick={() => setDialog(false)}>Отправить на подпись</Button>
        </div>
      </Dialog>
    </WorkspaceLayout>
  );
}
