// Page 6: contractors and procurement — the contractor's cabinet, price comparison, purchasing, the QR check.
import { C, badge, board, btn, cabinet, card, check, col, field, figure, fileRow, grid, kv, listRow, mono, msg, notice, person, row, shell, spacer, split, tabs, tbl, turn, tx, who } from "./lib.mjs";

const P = { object: { stage: 3 }, counts: { supply: 2 } };

board("ContractorCabinet", "Кабинет подрядчика: пакет по ссылке", "supply", 1360, cabinet({
  who: "Шухрат Исмаилов · ООО «ЭлектроМонтаж»",
  body: [
    `<div>${tx("caption", "KRK-004 · Дом на Садовой · пакет для подрядчика", C.ink2)}${tx("display", "Электрика", C.ink, "margin-top: 4px", "h1")}${row(8, [mono("v1.4"), badge("Черновик — не для производства", "attention")], "margin-top: 8px; flex-wrap: wrap")}</div>`,
    card([row(8, [turn("Ждёт вас"), tx("label", "Подтвердите, что получили версию v1.4")], "flex-wrap: wrap"), tx("bodySm", "Изменение с v1.3: перенесён выключатель санузла из-за новой двери.", C.ink2), btn("Получил версию v1.4", "primary")], { border: C.attention }),
    card([fileRow("Задание и запрос цены", "PDF · 6 листов", btn("Открыть", "secondary", { sm: true })), fileRow("Чертежи", "PDF · 9 листов", btn("Открыть", "secondary", { sm: true })), fileRow("Схемы и привязки", "PDF · 4 листа", btn("Открыть", "secondary", { sm: true })), fileRow("Ведомость материалов", "Таблица · 86 позиций", btn("Открыть", "secondary", { sm: true })), btn("Скачать всё одним файлом", "quiet", { sm: true, icon: "download" })], { title: "Документы", gap: 0 }),
    card([row(12, [field("Цена работ, $", "2 900", { mono: true, extra: "flex: 1 1 140px" }), field("Цена материалов, $", "2 200", { mono: true, extra: "flex: 1 1 140px" }), field("Срок, дней", "21", { mono: true, extra: "flex: 1 1 100px" })], "flex-wrap: wrap; align-items: flex-start"), field("Условия и оговорки", "Материалы по ведомости, кабель ВВГнг. Аванс 30 %.", { kind: "area", rows: 2 }), row(12, [btn("Приложить своё КП", "secondary", { icon: "paperclip", sm: true }), spacer(), btn("Подать цену", "primary")], "flex-wrap: wrap")], { title: "Ваша цена" }),
    card([msg("Шухрат Исмаилов", "Подрядчик", "20 декабря", "Какая высота розеток у кухонного острова? На листе 4 не указано."), msg("Дильшод Юсупов", "Электрика", "20 декабря", "Уточняем у архитектора, ответим в этой переписке."), field("Вопрос по пакету", "", { kind: "area", rows: 2, ph: "Напишите вопрос проектировщику" }), row(12, [spacer(), btn("Отправить вопрос", "secondary")])], { title: "Вопросы и ответы" }),
  ],
}), { interactive: true });

board("Tenders", "Подрядчики: запросы и сравнение цен", "supply", 1360, shell({
  ...P, active: "supply", crumbs: ["Объекты", "KRK-004 Дом на Садовой", "Закупка", "Подрядчики"], title: "Подрядчики",
  sub: "Кому отправлен каждый пакет, кто ответил и чья цена ближе к смете.",
  actions: [btn("Отправить пакет", "primary", { icon: "send", href: "Invite.dc.html" })],
  body: [
    tabs(["Подрядчики", "Материалы: ведомость", "Заявки · 3", "Заказы и поставки · 5"], 0),
    card([tbl([{ h: "Подрядчик", w: 26 }, { h: "Версия", w: 10 }, { h: "Цена", w: 14, right: true }, { h: "К смете", w: 12, right: true }, { h: "Срок", w: 10, right: true }, { h: "Состояние", w: 16 }, { h: "", w: 12, right: true }], [
      ["ООО «ЭлектроМонтаж»", mono("v1.4"), mono("5 100 $"), `<span style="color: ${C.dangerInk}">${mono("+ 8,9 %", C.dangerInk)}</span>`, mono("21 дн."), badge("Цена подана", "info"), btn("Выбрать", "secondary", { sm: true })],
      ["ИП Саттаров", mono("v1.4"), mono("4 750 $"), mono("+ 1,4 %"), mono("28 дн."), badge("Цена подана", "info"), btn("Выбрать", "primary", { sm: true })],
      ["«Свет и Сила»", mono("v1.3"), mono("4 600 $"), mono("− 1,8 %"), mono("25 дн."), badge("Цена по старой версии", "attention", "refresh-cw"), btn("Запросить заново", "quiet", { sm: true })],
    ], { minW: 860 }), tx("bodySm", "Смета затрат по пакету: 4 684 $. Цена по старой версии в сравнение не идёт.", C.ink2)], { title: "Электрика", meta: badge("3 ответа из 3", "ok") }),
    card([tbl([{ h: "Подрядчик", w: 26 }, { h: "Версия", w: 10 }, { h: "Цена", w: 14, right: true }, { h: "К смете", w: 12, right: true }, { h: "Срок", w: 10, right: true }, { h: "Состояние", w: 16 }, { h: "", w: 12, right: true }], [
      ["ИП Ким", mono("v1.2"), mono("7 900 $"), mono("+ 6,1 %"), mono("26 дн."), badge("Цена подана", "info"), btn("Выбрать", "secondary", { sm: true })],
      ["«ТеплоДом»", mono("v1.2"), "<br>", "<br>", "<br>", badge("Ждём 5 дней", "danger"), btn("Напомнить", "quiet", { sm: true })],
    ], { minW: 860 })], { title: "Отопление и вода", meta: badge("1 ответ из 2", "attention") }),
  ],
}));

board("Procurement", "Закупка: заявки, заказы, поставки", "supply", 1360, shell({
  object: { stage: 4 }, role: "Снабжение", active: "supply", counts: { supply: 2 }, title: "Закупка",
  sub: "Ведомость материалов из проекта превращается в заявки, заказы и поставки на объект.",
  actions: [btn("Новая заявка", "primary", { icon: "plus" })],
  body: [
    tabs(["Подрядчики", "Материалы: ведомость", "Заявки · 3", "Заказы и поставки · 5"], 3),
    grid(4, 24, [card(figure("Заказано", "18 940 $", "из 26 300 $ материалов"), { pad: 20 }), card(figure("Ждёт вашего хода", "2", "заявки прораба", C.attentionInk), { pad: 20 }), card(figure("Поставки на неделе", "2"), { pad: 20 }), card(figure("Опаздывает", "1", "окна, на 4 дня", C.dangerInk), { pad: 20 })]),
    tbl([{ h: "Что", w: 26 }, { h: "Нужно к", w: 12 }, { h: "Поставщик", w: 18 }, { h: "Сумма", w: 12, right: true }, { h: "К ведомости", w: 12, right: true }, { h: "Состояние", w: 20 }], [
      [`${tx("label", "Кабель и щитовое оборудование")}${tx("bodySm", "Заявка прораба № 7 · 42 позиции", C.ink2)}`, "1 марта", "«ЭлектроОпт»", mono("2 140 $"), mono("− 2 %"), badge("Поставлено 27 февраля", "ok")],
      [`${tx("label", "Трубы и коллекторы тёплого пола")}${tx("bodySm", "Заявка прораба № 9 · 18 позиций", C.ink2)}`, "10 марта", "«ТеплоСнаб»", mono("1 870 $"), mono("+ 3 %"), badge("В пути, будет 9 марта", "info")],
      [`${tx("label", "Окна и балконная дверь")}${tx("bodySm", "Из пакета «Изделия и мебель» v1.4 · 12 изделий", C.ink2)}`, "1 апреля", "«Окна Плюс»", mono("5 310 $"), mono("+ 1 %"), badge("Опаздывает на 4 дня", "danger")],
      [`${tx("label", "Плитка для санузла")}${tx("bodySm", "Заявка прораба № 11 · выбор заказчика", C.ink2)}`, "6 апреля", "<br>", "<br>", "<br>", turn("Выберите поставщика")],
      [`${tx("label", "Штукатурная смесь")}${tx("bodySm", "Заявка прораба № 12 · 60 мешков", C.ink2)}`, "23 марта", "<br>", "<br>", "<br>", turn("Выберите поставщика")],
    ], { minW: 900 }),
  ],
}));

board("QR", "Проверка листа по QR-коду", "supply", 1360, cabinet({
  body: [
    `<div>${tx("caption", "Проверка документа", C.ink2)}${tx("display", "Этот лист устарел", C.ink, "margin-top: 4px", "h1")}</div>`,
    notice("danger", "Не работайте по этому листу", "У вас версия v1.3. Действует версия v1.4 от 20 декабря."),
    card(kv([["Документ", "Электрика · Чертежи, лист 4"], ["Объект", mono("KRK-004")], ["Ваша версия", mono("v1.3")], ["Действующая версия", mono("v1.4")], ["Что изменилось", "Перенесён выключатель санузла"]], 2), { title: "Что это за лист" }),
    card([tx("body", "Действующую версию выдаёт прораб или ГИП объекта. Если у вас есть ссылка на пакет, откройте её.", C.ink), btn("Открыть мой пакет", "primary", { href: "ContractorCabinet.dc.html" })], { title: "Что делать" }),
  ],
}), { interactive: true });
