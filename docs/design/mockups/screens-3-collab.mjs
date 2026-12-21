// Page 3: joint work — issues, proposals, the ГИП's decision, the assistant, notifications.
import { AI, C, origin, trio, badge, board, btn, card, check, col, dialog, diff, field, figure, kv, listRow, mono, msg, notice, person, row, sheet, shell, spacer, split, tabs, tbl, turn, tx, who } from "./lib.mjs";

const COUNTS = { issues: 2 };

board("Issues", "Замечания: список", "collab", 1360, shell({
  active: "issues", counts: COUNTS, title: "Замечания",
  sub: "Вопросы и правки по объекту: у каждого место на модели и тот, чей ход.",
  actions: [btn("Новое замечание", "primary", { icon: "plus" })],
  body: [
    tabs(["Ждут меня · 2", "Я жду других · 3", "Все открытые · 7", "Закрытые · 18"], 0),
    row(12, [field("Раздел", ["Все разделы", "Архитектура", "Электрика", "Отопление и вода", "Изделия и мебель", "Участок"], { kind: "select", extra: "flex: 1 1 200px" }), field("Вид", ["Все", "Предложение изменить", "Вопрос", "Замечание со стройки"], { kind: "select", extra: "flex: 1 1 200px" }), field("Поиск", "", { ph: "Марка, комната или слово", extra: "flex: 2 1 280px" })], "flex-wrap: wrap; align-items: flex-end"),
    tbl([{ h: "№", w: 6 }, { h: "Замечание", w: 30 }, { h: "Где", w: 14 }, { h: "Раздел", w: 12 }, { h: "Чей ход", w: 13 }, { h: "Срок", w: 9 }, { h: "Состояние", w: 16 }], [
      [mono("12"), `<a href="Issue.dc.html" style="font-weight: 500">Окно О8 на кухне расширить до 1400 мм</a>${tx("bodySm", "Бахтиёр Назаров · сегодня, 09:40", C.ink2)}`, `${mono("О8")} · Кухня`, "Архитектура", turn(), "23 дек", badge("Предложение на решении", "attention")],
      [mono("11"), `<a href="Issue.dc.html" style="font-weight: 500">Розетки у кухонного острова: уточнить высоту</a>${tx("bodySm", "Дильшод Юсупов · вчера, 17:12", C.ink2)}`, "Кухня", "Электрика", turn(), badge("Просрочено", "danger"), badge("Вопрос к вам", "info")],
      [mono("10"), `<a href="Issue.dc.html" style="font-weight: 500">Дверь Д6 сузить до 700 мм</a>${tx("bodySm", "Азиз Рахимов, заказчик · 20 декабря", C.ink2)}`, `${mono("Д6")} · Санузел`, "Архитектура", who("Азиз Рахимов"), "—", badge("Устранено, ждёт проверки", "info")],
      [mono("9"), `<a href="Issue.dc.html" style="font-weight: 500">Тёплый пол на веранде: нужна ли петля</a>${tx("bodySm", "Елена Ким · 19 декабря", C.ink2)}`, "Веранда", "Отопление и вода", who("Азиз Рахимов"), "30 дек", badge("Ждём заказчика", "neutral")],
    ], { minW: 860 }),
  ],
}));

const issueMain = [
  card([
    row(8, [badge("Предложение изменить", "info"), badge("Архитектура", "neutral"), spacer(), tx("caption", "№ 12 · открыто сегодня, 09:40", C.ink3)], "flex-wrap: wrap"),
    diff("ширина окна О8", "1200 мм", "1400 мм"),
    tx("body", "На кухне темно у рабочей зоны. Проём ещё не закладывали, расширить можно без переделок.", C.ink),
    row(8, [person("Бахтиёр Назаров", "Прораб"), spacer(), btn("Показать на модели", "quiet", { icon: "box", sm: true, href: "Model.dc.html" })], "flex-wrap: wrap"),
  ]),
  card([
    tbl([{ h: "Что затронуто", w: 34 }, { h: "Раздел", w: 20 }, { h: "Что произойдёт", w: 46 }], [
      ["Чертежи: план и фасад", "Архитектура", "Пересоберутся, выйдет версия v1.5"],
      ["Ведомость окон", "Изделия и мебель", "Окно О8: новый размер, +1 позиция стеклопакета"],
      ["Перемычка над проёмом", "Конструкции", badge("Нужна подпись инженера", "attention", "pen-line")],
      ["Розетка под окном", "Электрика", "Проверить расстояние до откоса"],
    ], { dense: true, minW: 560 }),
    row(32, [figure("Смета", "+ 185 $", "окно и откосы"), figure("Срок", "+ 0 дней", "проём не начат"), figure("Выданные документы", "2 пакета", "нужно выдать заново")], "flex-wrap: wrap; align-items: flex-start"),
    `<div style="display: flex; flex-direction: column; gap: 8px; padding: 12px 16px; border-radius: 8px; background: ${C.ground}">${row(8, [origin("ai", "Сводка ИИ-ГИП")])}${tx("bodySm", "Проём не начат, переделок на объекте нет. Риск один: при 1400 мм текущий уголок перемычки не проходит по длине. Розетка под окном остаётся в 180 мм от откоса, это допустимо.", C.ink)}</div>`,
  ], { title: "Что изменится", meta: origin("code", "Посчитано расчётом") }),
  card([
    msg("Бахтиёр Назаров", "Прораб", "09:40", "Предлагаю расширить, пока стена не закрыта. Фото проёма приложил."),
    msg("Тимур Алиев", "Конструктор", "10:15", "Перемычку надо пересчитать: при 1400 мм текущий уголок не проходит. Дам расчёт до завтра."),
    row(12, [field("Ответ", "", { kind: "area", ph: "Напишите ответ или вопрос", rows: 2, extra: "flex: 1 1 320px" })], "align-items: flex-end; flex-wrap: wrap"),
    row(12, [btn("Приложить фото", "secondary", { icon: "camera", sm: true }), spacer(), field("Передать ход", ["Оставить у меня", "Тимур Алиев · Конструктор", "Бахтиёр Назаров · Прораб", "Азиз Рахимов · Заказчик"], { kind: "select", extra: "flex: 0 1 280px" }), btn("Отправить", "secondary")], "flex-wrap: wrap; align-items: flex-end"),
  ], { title: "Переписка" }),
];
const issueSide = [
  card([
    row(8, [turn(), tx("label", "Решение за вами")]),
    trio(["ok", "Затронутое посчитано"], ["ok", "Сводка готова"], ["wait", "Нет подписи инженера"]),
    tx("bodySm", "Принять можно после подписи конструктора по перемычке. Сейчас доступно «Вернуть» и «Отклонить».", C.ink2),
    btn("Принять и пересобрать документы", "off", { block: true }),
    btn("Вернуть на доработку", "secondary", { block: true }),
    btn("Отклонить", "quiet", { block: true }),
  ], { title: "Решение", border: C.attention }),
  card([
    kv([["Срок решения", "23 декабря"], ["Влияет на цену", "Да"], ["Влияет на срок", "Нет"]]),
    tx("bodySm", "Закрывает автор или ведущий объекта. Исполнитель отмечает «Устранено, ждёт проверки».", C.ink2),
  ], { title: "Срок и влияние" }),
  card(kv([["Элемент", `${mono("О8")} · окно, кухня, стена 3`], ["Размер сейчас", mono("1200 × 1500 мм")], ["Откуда размер", "Замер на объекте, 18 декабря"], ["Стадия объекта", "Проект"]]), { title: "Элемент" }),
  card([
    listRow(tx("label", "Создано") + tx("bodySm", "Бахтиёр Назаров · 09:40", C.ink2), badge("Готово", "ok")),
    listRow(tx("label", "Проверка смежных разделов") + tx("bodySm", "ИИ-ГИП проверил 4 раздела · ждём конструктора", C.ink2), badge("Идёт", "attention")),
    listRow(tx("label", "Решение ведущего объекта") + tx("bodySm", "Рустам Каримов", C.ink2), badge("Ждёт", "neutral", false)),
    listRow(tx("label", "Документы пересобраны"), badge("Ждёт", "neutral", false)),
    listRow(tx("label", "Выдано заново") + tx("bodySm", "Электрика, Общестрой", C.ink2), badge("Ждёт", "neutral", false), { last: true }),
  ], { title: "Ход замечания", gap: 0 }),
];
const issuePage = (overlay = "") => shell({
  active: "issues", counts: COUNTS, crumbs: ["Объекты", "KRK-004 Дом на Садовой", "Замечания", "№ 12"],
  title: "Окно О8 на кухне расширить до 1400 мм", body: split(issueMain, issueSide), overlay,
});
board("Issue", "Замечание: предложение и решение", "collab", 1360, issuePage());
board("Decision", "Подтверждение решения (диалог)", "collab", 1360, issuePage(dialog("Принять изменение окна О8?", [
  tx("body", "Ширина станет 1400 мм. Это меняет обмеры дома: чертежи, ведомости и смета пересоберутся, выйдут новые версии.", C.ink),
  notice("attention", "Подпись инженера получена", "Тимур Алиев подтвердил перемычку 21 декабря, 11:02."),
  check("Я проверил размер и последствия", true),
  check("Сообщить заказчику об изменении сметы на + 185 $", true),
], [btn("Отмена", "secondary", { href: "Issue.dc.html" }), btn("Да, принять изменение", "primary", { href: "Issue.dc.html" })])));

board("Notifications", "Уведомления и их настройка", "collab", 1360, shell({
  object: null, active: "mywork", title: "Уведомления", sub: "События, которые касаются вас.",
  body: split([
    card([
      listRow(row(8, [turn(), tx("label", "Замечание № 12: решение за вами")]) + tx("bodySm", "KRK-004 · Окно О8 на кухне расширить до 1400 мм · 10:15", C.ink2), btn("Открыть", "secondary", { sm: true, href: "Issue.dc.html" })),
      listRow(tx("label", "Заказчик согласовал КП № 2") + tx("bodySm", "KRK-003 Гостевой дом у канала · вчера, 19:04", C.ink2), btn("Открыть", "secondary", { sm: true })),
      listRow(tx("label", "Пакет «Электрика» v1.4 получен подрядчиком") + tx("bodySm", "KRK-004 · ООО «ЭлектроМонтаж» подтвердило получение · вчера, 15:30", C.ink2), btn("Открыть", "secondary", { sm: true }), { last: true }),
    ], { title: "Новые", gap: 0 }),
  ], [
    card([
      field("Куда присылать", ["Telegram", "Только в портале"], { kind: "select" }),
      check("Ход перешёл ко мне — всегда включено", true), check("Принято решение по моему замечанию", true), check("Вышла новая версия документов моего раздела", true), check("Сводка раз в день в 18:00", false),
      btn("Сохранить", "primary"),
    ], { title: "Настройка" }),
  ]),
}));
