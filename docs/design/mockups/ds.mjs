// Builds the design-system package from the same kit: node docs/design/mockups/ds.mjs <out-dir>
// Writes <out>/project/{README.md,tokens.json,components/<Comp>/{preview.html,README.md}} and the mark.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { AI, C, MARK_SVG, STEPS, TOKENS, origin, trio, avatar, badge, btn, card, check, col, dialog, diff, field, figure, fileRow, grid, listRow, mono, msg, notice, person, progress, row, sheet, slot, stagebar, tabs, tbl, turn, tx, who } from "./lib.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(process.argv[2] ?? "ds_out");
const FONTS = `<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500&display=swap" rel="stylesheet">`;
const SANS = TOKENS.type.families.sans.replace(/"/g, "'");
const wrap = (inner, bg = C.ground) => `<div style="padding: 24px; background: ${bg}; color: ${C.ink}; font-family: ${SANS}; display: flex; flex-direction: column; gap: 16px">${inner}</div>`;
const overlay = (inner, h) => `<div style="position: relative; height: ${h}px; background: ${C.ground}; font-family: ${SANS}; color: ${C.ink}; overflow: hidden">${inner}</div>`;

const COMPONENTS = [
  ["Button", "Действия", 120, wrap(row(12, [btn("Принять изменение", "primary"), btn("Вернуть на доработку", "secondary"), btn("Отклонить", "quiet"), btn("Удалить модель", "danger"), btn("Утвердить версию", "off"), btn("Открыть", "secondary", { sm: true }), btn("Новое замечание", "primary", { icon: "plus" })], "flex-wrap: wrap")),
    "Кнопка называет действие и его предмет. На экране одна главная кнопка (`brand`). Обычная — для остальных действий, тихая — для отмены и перехода, опасная (`danger`) — только для необратимого, недоступная показывает действие, условие которого ещё не выполнено (причина пишется рядом). Высота 44px; 36px только в строке таблицы."],
  ["StatusBadge", "Состояние", 96, wrap(row(8, [badge("Черновик", "attention"), badge("Устарел", "attention", "refresh-cw"), badge("Нужна подпись инженера", "attention", "pen-line"), badge("Утверждён", "ok"), badge("Отклонено", "danger"), badge("Цена подана", "info"), badge("Не начат", "neutral")], "flex-wrap: wrap")),
    "Значок состояния — слово на подложке. Пять тонов: внимание, успех, отказ, справка, нейтральный. Слово берётся из единого словаря состояний; у сигнальных тонов есть пиктограмма, чтобы смысл не держался на цвете."],
  ["TurnMark", "Состояние", 96, wrap(row(12, [turn(), turn("Ждёт вашего решения"), turn("Ждёт вас · 2"), tx("bodySm", "Единственная сплошная охра в интерфейсе.", C.ink2)], "flex-wrap: wrap")),
    "Метка хода показывает, что запись ждёт именно этого человека. Сплошная охра `attention` с текстом `ink` больше нигде не применяется, поэтому её видно на любом экране."],
  ["Notice", "Состояние", 260, wrap(col(12, [notice("attention", "Пакет «Изделия и мебель» устарел", "После версии v1.3 изменилась дверь Д6.", btn("Пересобрать", "secondary", { sm: true })), notice("ok", "У исполнителя действующая версия", "Подрядчик подтвердил получение v1.5."), notice("danger", "Не работайте по этому листу", "Действует версия v1.4."), notice("info", "Что будет дальше", "Объект откроется на стадии «Обмер».")])),
    "Плашка-сообщение говорит о состоянии страницы или блока: что случилось и что делать. Не больше одной на блок. Не используется вместо подтверждения (для него диалог)."],
  ["Field", "Ввод", 300, wrap(grid(2, 16, [field("Название", "Дом на Садовой"), field("Площадь, м²", "148", { mono: true }), field("Доступ", ["Ведёт раздел", "Исполнитель"], { kind: "select", hint: "Пять уровней закреплены в программе" }), field("Ширина, мм", "14000", { mono: true, error: "Ширина больше длины стены (6200 мм)" }), field("Что изменить", "Хочу остров поменьше.", { kind: "area", rows: 2 }), col(12, [check("Я проверил размер и последствия", true), check("Сообщить заказчику", false, "Уйдёт уведомление в кабинет")])]), C.surface),
    "Поле — подпись сверху, само поле 44px, пояснение или ошибка снизу. Текст в поле всегда 16px. Числа и размеры набираются моноширинным. Ошибка говорит, что не так и какое значение допустимо."],
  ["Card", "Данные", 250, wrap(grid(2, 24, [card([tx("body", "Карточка отделена линией `line`, без тени.", C.ink2), row(32, [figure("Смета затрат", "42 457 $", "4 пакета"), figure("Срок", "+ 0 дней", "проём не начат")])], { title: "Что изменится", action: btn("Открыть", "quiet", { sm: true }) }), card([row(8, [turn(), tx("label", "Решение за вами")]), tx("bodySm", "Карточка с границей `attention` — единственный блок на странице, где нужно ваше действие.", C.ink2)], { title: "Решение", border: C.attention })])),
    "Карточка — блок страницы с заголовком `h2`. Отступ 24px (16px на телефоне). Ключевая цифра внутри: подпись `caption`, значение `data-lg`, пояснение `body-sm`. Карточка с границей `attention` на странице одна: в ней действие, которого ждут от человека."],
  ["DataTable", "Данные", 250, wrap(tbl([{ h: "Пакет", w: 30 }, { h: "Версия", w: 14 }, { h: "Состояние", w: 22 }, { h: "Выдан", w: 20 }, { h: "Затраты", w: 14, right: true }], [["Электрика", mono("v1.4"), badge("Черновик", "attention"), who("Шухрат Исмаилов"), mono("4 684 $")], ["Общестрой", mono("v1.5"), badge("Утверждён", "ok"), who("Бахтиёр Назаров"), mono("18 451 $")]], { foot: ["Итого", "", "", "", mono("23 135 $")] })),
    "Таблица — для записей, которые сравнивают по столбцам. Шапка на `sunken`, строки разделены линией, числа справа моноширинным, итог в подвале. На узком экране прокручивается в своей рамке. В коде — TanStack Table."],
  ["Tabs", "Навигация", 110, wrap(tabs(["Ждут меня · 2", "Я жду других · 3", "Все открытые · 7", "Закрытые · 18"], 0)),
    "Вкладки — срезы одного списка или части одной записи. Число после точки — сколько записей в срезе. Вкладки не заменяют разделы навигации."],
  ["StageBar", "Навигация", 270, wrap(col(16, [card([stagebar(2)], { pad: 20 }), card([stagebar(3, STEPS)], { pad: 20 })])),
    "Одна полоса для двух путей. Восемь стадий объекта — на обзоре объекта. Шесть шагов задания — вверху каждого задания, чьё бы оно ни было: специалиста, исполнителя или ИИ-ГИП. Пройденное отмечено `ok`, текущее — `brand`."],
  ["OriginMark", "Состояние", 120, wrap(row(12, [origin("code"), origin("ai"), origin("human", "Утвердил: Рустам Каримов"), origin("proxy", "Внесла Нодира Саидова"), badge("Только сообщает", "neutral", "bell")], "flex-wrap: wrap")),
    "Метка происхождения отвечает на вопрос «откуда это»: посчитано расчётом, предложено ИИ-ГИП, утверждено человеком или внесено за участника, который не работает в портале. Ставится у цифры, документа и ответа, по которым принимают решение. Рисуется значком состояния; словарь из четырёх меток закрыт."],
  ["RuleRow", "Состояние", 230, wrap(col(16, [trio(["ok", "Сходится"], ["ok", "Предложено"], ["wait", "Ждёт вас"]), trio(["bad", "Нет протокола замера"], ["ok", "Фото сверены с чек-листом"], ["off", "После сдачи"])]), C.surface),
    "Строка правила «Расчёт решает, ИИ-ГИП предлагает, человек утверждает». Стоит в карточке решения: в задании, замечании, приёмке, поручении ИИ-ГИП. Показывает, что уже проверено и чего не хватает. Порядок ячеек не меняется."],
  ["ChangeDiff", "Данные", 130, wrap(diff("ширина окна О8", "1200 мм", "1400 мм"), C.surface),
    "«Было → Станет» — единственный способ показать изменение размера, цены или срока. Старое значение зачёркнуто на `sunken`, новое на `brand-tint`. Применяется в замечании, допсоглашении, кабинете заказчика и предложении ИИ-ГИП."],
  ["Thread", "Данные", 360, wrap(col(16, [msg("Бахтиёр Назаров", "Прораб", "09:40", "Предлагаю расширить, пока стена не закрыта."), msg("Тимур Алиев", "Конструктор", "10:15", "Перемычку надо пересчитать, дам расчёт до завтра."), msg(AI, "отвечает по документам", "10:16", "Текущий уголок рассчитан на проём до 1250 мм.", row(8, [origin("code", "Общестрой v1.5, лист 6")], "margin-top: 8px")), listRow(person("Елена Ким", "Отопление и вода"), badge("Ждёт 2 дня", "attention"), { last: true })]), C.surface),
    "Переписка — сообщения с именем, тем, кем участник работает, и временем. ИИ-ГИП — такой же участник со своим знаком; под его ответом стоит источник. Ход передаётся только тому, кто есть в команде объекта."],
  ["FileRow", "Данные", 230, wrap(card([fileRow("Чертежи", "PDF · 9 листов · v1.4", btn("Открыть", "secondary", { sm: true })), fileRow("Ведомость материалов", "Таблица · 86 позиций · 4 684 $", btn("Открыть", "secondary", { sm: true })), progress(54, "Готовность"), grid(4, 8, [slot("Фото", "1 / 1"), slot("Фото", "1 / 1"), slot("Фото", "1 / 1"), slot("Фото", "1 / 1")])], { gap: 8 })),
    "Строка файла — документ с версией и одним действием. Рядом показаны полоса готовности и место под фото из отчёта."],
  ["Sheet", "Окна", 520, overlay(sheet("Новый объект", [field("Название", "Дом на Садовой"), field("Заказчик", "Азиз Рахимов"), notice("info", "Что будет дальше", "Объект откроется на стадии «Идея».")], [btn("Отмена", "secondary"), btn("Создать объект", "primary")], "Стадия 1 из 8 · Идея"), 520),
    "Боковая панель создаёт или изменяет запись, не уводя со страницы. Ширина 480px, на телефоне во весь экран. В ней же идёт разговор с ИИ-ГИП и запись «за участника». Действия внизу справа: отмена, затем главное."],
  ["ConfirmDialog", "Окна", 420, overlay(dialog("Принять изменение окна О8?", [tx("body", "Ширина станет 1400 мм. Чертежи, ведомости и смета пересоберутся.", C.ink), check("Я проверил размер и последствия", true)], [btn("Отмена", "secondary"), btn("Да, принять изменение", "primary")]).replace("padding: 120px 16px 16px", "padding: 48px 16px 16px"), 420),
    "Диалог — только подтверждение необратимого: принять изменение, утвердить версию, одобрить строительство, удалить. Заголовок — вопрос, кнопка повторяет действие словами. Формы в диалог не кладём: для них боковая панель."],
];

const proj = path.join(out, "project");
for (const [name, group, height, html, readme] of COMPONENTS) {
  const dir = path.join(proj, "components", name);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "preview.html"), `<!-- @dsCard group="${group}" height=${height} -->\n<!doctype html><html lang="ru"><head><meta charset="utf-8">${FONTS}<style>body{margin:0}.t{border-collapse:separate;border-spacing:0;overflow:clip}</style></head><body>${html}</body></html>\n`);
  fs.writeFileSync(path.join(dir, "README.md"), `${readme}\n`);
}

// The cover: palette blocks laid out like rooms of a plan, crossed by drawing axes.
const cover = `<!-- @dsCard height=288 -->
<!doctype html><html lang="ru"><head><meta charset="utf-8">${FONTS}<style>
body{margin:0}
.cv{position:relative;width:960px;height:288px;background:var(--ground, ${C.ground});overflow:hidden;font-family:${SANS}}
.deep{fill:var(--brand-deep, ${C.brandDeep})}.brand{fill:var(--brand, ${C.brand})}.att{fill:var(--attention, ${C.attention})}.tint{fill:var(--brand-tint, ${C.brandTint})}.sunk{fill:var(--sunken, ${C.sunken})}
.room{rx:var(--radius-sm, 6px)}
.axis{stroke:var(--line-strong, ${C.lineStrong});stroke-width:1;fill:none}
.bub{fill:var(--ground, ${C.ground});stroke:var(--line-strong, ${C.lineStrong});stroke-width:1}
.nm{position:absolute;left:32px;bottom:60px;margin:0;font-size:112px;line-height:.95;font-weight:600;letter-spacing:-0.03em;color:var(--ink, ${C.ink})}
.tg{position:absolute;left:36px;bottom:32px;margin:0;width:420px;font-size:14px;line-height:20px;color:var(--ink-2, ${C.ink2})}
</style></head><body><div class="cv">
<svg aria-hidden="true" width="960" height="288" viewBox="0 0 960 288" style="position:absolute;inset:0">
<!-- blocks: brand-deep 192x160, brand 288x96 (bleeds right), attention 96x64, brand-tint 192x128 (bleeds right), sunken 288x64 — sides are multiples of space-6 (32px)
     arrangement: a flush modular grid, read as rooms of a floor plan, bleeding off the right edge
     pattern: a few hairline rules — "editorial, borders not shadows" row, drawn as the setting-out axes of a drawing with their bubbles: the product is built on measured geometry
     steps and radii: space-6 module, radius-sm corners, line-strong hairline at 1px -->
<rect class="deep room" x="512" y="32" width="192" height="160"></rect>
<rect class="brand room" x="704" y="32" width="288" height="96"></rect>
<rect class="att room" x="704" y="128" width="96" height="64"></rect>
<rect class="tint room" x="800" y="128" width="192" height="128"></rect>
<rect class="sunk room" x="512" y="192" width="288" height="64"></rect>
<path class="axis" d="M512 16V288M704 16V288M800 16V288M496 32H960M496 192H960"></path>
<circle class="bub" cx="512" cy="12" r="6"></circle><circle class="bub" cx="704" cy="12" r="6"></circle><circle class="bub" cx="800" cy="12" r="6"></circle><circle class="bub" cx="490" cy="32" r="6"></circle><circle class="bub" cx="490" cy="192" r="6"></circle>
</svg>
<h1 class="nm">Каркас</h1>
<p class="tg">Строительный объект от обмера до сдачи в одном месте.</p>
</div></body></html>
`;
fs.mkdirSync(path.join(proj, "components", "Cover"), { recursive: true });
fs.writeFileSync(path.join(proj, "components", "Cover", "preview.html"), cover);

fs.copyFileSync(path.join(HERE, "../tokens.json"), path.join(proj, "tokens.json"));
fs.copyFileSync(path.join(HERE, "../DESIGN_CODE.md"), path.join(proj, "README.md"));
fs.mkdirSync(path.join(HERE, "../assets"), { recursive: true });
fs.writeFileSync(path.join(HERE, "../assets/karkas-mark.svg"), MARK_SVG(32).replace(' role="img" aria-label="Каркас"', ' xmlns="http://www.w3.org/2000/svg"').replace(' style="flex: none"', "").replace(/><\/(rect|polygon|circle)>/g, "/>") + "\n");
fs.mkdirSync(path.join(proj, "assets", "Logos"), { recursive: true });
fs.writeFileSync(path.join(proj, "assets", "Logos", "README.md"), "Знак «Каркас»: буква «К» как узел каркаса на плашке `brand-deep`, точка стыка — `attention`. Многоцветный, не перекрашивается. Наименьший размер 24px. Надпись рядом со знаком набирается текстом (Inter 600), отдельного файла логотипа нет.\n");
console.log(COMPONENTS.length, "components");
