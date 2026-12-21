// Page 6: contractors and procurement — the contractor's cabinet, price comparison, purchasing, the QR check.
import { AI, C, STEPS, origin, sheet, slot, stagebar, trio, grid as g2, badge, board, btn, cabinet, card, check, col, field, figure, fileRow, grid, kv, listRow, mono, msg, notice, person, row, shell, spacer, split, tabs, tbl, turn, tx, who } from "./lib.mjs";

const P = { object: { stage: 4 }, counts: { supply: 2 } };

board("ContractorCabinet", "Кабинет исполнителя: запрос цены по ссылке", "exec", 1360, cabinet({
  who: "Шухрат Исмаилов · ООО «ЭлектроМонтаж»",
  body: [
    `<div>${tx("caption", "KRK-004 · Дом на Садовой · запрос цены исполнителю", C.ink2)}${tx("display", "Электрика", C.ink, "margin-top: 4px", "h1")}${row(8, [mono("v1.4"), badge("Черновик — не для производства", "attention")], "margin-top: 8px; flex-wrap: wrap")}</div>`,
    card([row(8, [turn("Ждёт вас"), tx("label", "Подтвердите, что получили версию v1.4")], "flex-wrap: wrap"), tx("bodySm", "Изменение с v1.3: перенесён выключатель санузла из-за новой двери.", C.ink2), btn("Получил версию v1.4", "primary")], { border: C.attention }),
    card([fileRow("Задание и запрос цены", "PDF · 6 листов", btn("Открыть", "secondary", { sm: true })), fileRow("Чертежи", "PDF · 9 листов", btn("Открыть", "secondary", { sm: true })), fileRow("Схемы и привязки", "PDF · 4 листа", btn("Открыть", "secondary", { sm: true })), fileRow("Ведомость материалов", "Таблица · 86 позиций", btn("Открыть", "secondary", { sm: true })), btn("Скачать всё одним файлом", "quiet", { sm: true, icon: "download" })], { title: "Документы", gap: 0 }),
    card([row(12, [field("Цена работ, $", "2 900", { mono: true, extra: "flex: 1 1 140px" }), field("Цена материалов, $", "2 200", { mono: true, extra: "flex: 1 1 140px" }), field("Срок, дней", "21", { mono: true, extra: "flex: 1 1 100px" })], "flex-wrap: wrap; align-items: flex-start"), field("Условия и оговорки", "Материалы по ведомости, кабель ВВГнг. Аванс 30 %.", { kind: "area", rows: 2 }), row(12, [btn("Приложить своё КП", "secondary", { icon: "paperclip", sm: true }), spacer(), btn("Подать цену", "primary")], "flex-wrap: wrap")], { title: "Ваша цена" }),
    card([msg("Шухрат Исмаилов", "исполнитель", "20 декабря", "Какая высота розеток у кухонного острова? На листе 4 не указано."), msg("Дильшод Юсупов", "электрика", "20 декабря", "300 мм от чистого пола, «Схемы и привязки» v1.4, лист 3. На лист 4 добавим в следующей версии.", row(8, [origin("ai", "Ответ подготовил ИИ-ГИП"), origin("human", "Проверил Дильшод Юсупов")], "flex-wrap: wrap; margin-top: 8px")), field("Вопрос по пакету", "", { kind: "area", rows: 2, ph: "Напишите вопрос проектировщику" }), row(12, [spacer(), btn("Отправить вопрос", "secondary")])], { title: "Вопросы и ответы" }),
  ],
}), { interactive: true });

const EX = { wide: false, who: "Шухрат Исмаилов · ООО «ЭлектроМонтаж»", tabs: ["Мои задания", "Исходные", "Вопросы", "Оплаты"] };
board("ExecHome", "Кабинет исполнителя: мои задания", "exec", 1360, cabinet({
  ...EX, tab: 0,
  body: [
    `<div>${tx("caption", "KRK-004 · Дом на Садовой", C.ink2)}${tx("display", "Электрика", C.ink, "margin-top: 4px", "h1")}${tx("body", "Вы исполнитель по этому разделу. Здесь исходные, вопросы, сдача работ и оплаты.", C.ink2, "margin-top: 4px")}</div>`,
    card([row(8, [turn("Ждёт вас"), tx("label", "Вышла новая версия исходных: v1.5")], "flex-wrap: wrap"), tx("bodySm", "Кабель над окном О8 смещён после расширения проёма. Подтвердите, что работаете по новой версии.", C.ink2), btn("Открыть задание", "primary", { href: "ExecTask.dc.html" })], { border: C.attention }),
    card([
      listRow(tx("label", "Запрос цены: электрика") + tx("bodySm", "Цена подана 21 декабря · выбраны вы", C.ink2), origin("human", "Утверждено")),
      listRow(`<a href="ExecTask.dc.html" style="font-weight: 500">Электрика: скрытые работы</a>` + tx("bodySm", "Шаг 3 из 8 · Работа · срок 22 марта", C.ink2), badge("В работе", "info")),
      listRow(tx("label", "Электрика: чистовой монтаж") + tx("bodySm", "Начнётся после приёмки скрытых работ", C.ink2), badge("Не начато", "neutral", false), { last: true }),
    ], { title: "Мои задания", gap: 0 }),
    card([stagebar(2, STEPS), tx("bodySm", "Каждое задание идёт одним путём: получили исходные, сделали, сдали результат с фото. Его проверяют расчётом и внутри, собирают пакет и подписывают снаружи. После подписи открывается оплата этапа.", C.ink2)], { title: "Как идёт работа" }),
    card([
      listRow(tx("label", "Аванс 30 %") + tx("bodySm", "Получен 2 марта", C.ink2), mono("1 425 $")),
      listRow(tx("label", "Скрытые работы") + tx("bodySm", "После приёмки надзором", C.ink2), mono("1 900 $")),
      listRow(tx("label", "Чистовой монтаж") + tx("bodySm", "После приёмки", C.ink2), mono("1 425 $"), { last: true }),
    ], { title: "Оплаты", gap: 0 }),
    tx("bodySm", "Неудобно вести самим? Передайте материалы прорабу Бахтиёру Назарову: он внесёт их от вашего имени, а вы увидите запись здесь.", C.ink2),
  ],
}), { interactive: true });

board("ExecTask", "Кабинет исполнителя: исходные, вопросы, сдача результата", "exec", 1360, cabinet({
  ...EX, tab: 0,
  body: [
    `<div>${tx("caption", "KRK-004 · Дом на Садовой · задание", C.ink2)}${tx("h1", "Электрика: скрытые работы", C.ink, "margin-top: 4px", "h1")}${tx("body", "Прокладка кабеля и установка подрозетников до закрытия стен. Срок: 1 – 22 марта.", C.ink2, "margin-top: 4px")}</div>`,
    card([stagebar(2, STEPS)], { pad: 20 }),
    card([
      row(8, [turn("Ждёт вас"), tx("label", "Подтвердите, что получили версию v1.5")], "flex-wrap: wrap"),
      `<div style="display: flex; flex-direction: column; gap: 8px; padding: 12px 16px; border-radius: 8px; background: ${C.ground}">${row(8, [origin("ai", "Что изменилось с v1.4")])}${tx("bodySm", "Лист 3: кабель над окном О8 поднят на 200 мм, потому что проём стал шире. Остальные листы без изменений.", C.ink)}</div>`,
      fileRow("Чертежи", "v1.5 · PDF · 9 листов", btn("Открыть", "secondary", { sm: true })),
      fileRow("Схемы и привязки", "v1.5 · PDF · 4 листа", btn("Открыть", "secondary", { sm: true })),
      fileRow("Ведомость материалов", "v1.5 · таблица · 86 позиций", btn("Открыть", "secondary", { sm: true })),
      row(12, [btn("Скачать всё одним файлом", "quiet", { sm: true, icon: "download" }), spacer(), btn("Получил версию v1.5", "primary")], "flex-wrap: wrap"),
    ], { title: "Исходные", border: C.attention, gap: 12 }),
    card([
      msg("Шухрат Исмаилов", "исполнитель", "вчера", "На какой высоте ставить подрозетники у кухонного острова?"),
      msg("Дильшод Юсупов", "электрика", "вчера", "300 мм от чистого пола. «Схемы и привязки» v1.5, лист 3.", row(8, [origin("ai", "Ответ подготовил ИИ-ГИП"), origin("human", "Проверил Дильшод Юсупов")], "flex-wrap: wrap; margin-top: 8px")),
      field("Вопрос по заданию", "", { kind: "area", rows: 2, ph: "Вопрос уйдёт тому, кто ведёт раздел" }),
      row(12, [spacer(), btn("Отправить вопрос", "secondary")]),
    ], { title: "Вопросы" }),
    card([
      check("Кабель проложен по трассам из чертежа", true), check("Подрозетники на высотах из схемы привязок", true), check("Кабель над окном О8 смещён", true), check("Замер сопротивления изоляции приложен", false, "Приложите протокол: без него приёмка не пройдёт"),
      g2(4, 12, [slot("Кухня", "1 / 1"), slot("Гостиная", "1 / 1"), slot("Спальня", "1 / 1"), slot("Щит", "1 / 1")]),
      row(12, [btn("Добавить фото", "secondary", { icon: "camera", sm: true }), btn("Приложить файл", "secondary", { icon: "paperclip", sm: true }), spacer(), btn("Сдать на проверку", "off")], "flex-wrap: wrap"),
    ], { title: "Сдать результат" }),
    card([trio(["bad", "Нет протокола замера"], ["ok", "Фото есть по всем комнатам"], ["off", "Примет Олег Ли, независимый контроль"]), tx("bodySm", "После приёмки откроется оплата этапа: 1 900 $.", C.ink2)], { title: "Проверка и приёмка" }),
  ],
}), { interactive: true });

board("ProxyEntry", "Внести за участника (боковая панель)", "exec", 1360, shell({
  role: "Снабжение", active: "tasks", counts: { tasks: 1 }, crumbs: ["Объекты", "KRK-004 Дом на Садовой", "Задания", "Кухня и шкафы"], title: "Кухня и шкафы: раскрой и цена",
  sub: "Исполнитель: Цех «Мебель-Мастер». В портале не работает, за него вносит Нодира Саидова.", minH: 1040,
  body: [card([stagebar(3, STEPS)], { pad: 20 }), card(tx("body", "Страница задания остаётся под панелью.", C.ink2))],
  overlay: sheet("Внести за участника", [
    notice("info", "Цех «Мебель-Мастер» не работает в портале", "Запись появится от его имени с пометкой, что внесли вы."),
    field("Что вносим", ["Результат задания", "Подтверждение, что исходные получены", "Вопрос исполнителя", "Цена"], { kind: "select" }),
    `<div>${fileRow("Кухня_раскрой_v2.dxf", "1,2 МБ · получен в Telegram", btn("Убрать", "quiet", { sm: true }))}${fileRow("Смета цеха.pdf", "2 листа", btn("Убрать", "quiet", { sm: true }))}${btn("Добавить файл или фото", "secondary", { sm: true, icon: "upload", extra: "margin-top: 12px" })}</div>`,
    `<div style="display: flex; flex-direction: column; gap: 8px; padding: 12px 16px; border-radius: 8px; background: ${C.ground}">${row(8, [origin("ai", "ИИ-ГИП разобрал файлы")])}${tx("bodySm", "Раскрой: 14 деталей. Цена: 3 120 $, срок 18 дней. Столешница в раскрое 2400 мм, а в модели 2600 мм — уточните у цеха.", C.ink)}</div>`,
    row(12, [field("Как получено", ["Telegram", "Почта", "На бумаге", "По телефону"], { kind: "select", extra: "flex: 1 1 160px" }), field("Когда", "23 декабря", { extra: "flex: 1 1 120px" })], "align-items: flex-start; flex-wrap: wrap"),
    check("Участник подтвердил, что это окончательный вариант", true),
    tx("bodySm", "В архиве останется: чьё это, кто внёс, когда и как получено.", C.ink2),
  ], [btn("Отмена", "secondary", { href: "Team.dc.html" }), btn("Внести от имени участника", "primary", { href: "Tasks.dc.html" })], "Задание «Кухня и шкафы: раскрой и цена»"),
}));

board("Tenders", "Подрядчики: запросы и сравнение цен", "supply", 1360, shell({
  ...P, active: "supply", crumbs: ["Объекты", "KRK-004 Дом на Садовой", "Закупка", "Подрядчики"], title: "Подрядчики",
  sub: "Кому отправлен каждый пакет, кто ответил и чья цена ближе к смете. Запросы и сводку готовит ИИ-ГИП, исполнителя выбираете вы.",
  actions: [btn("Отправить пакет", "primary", { icon: "send", href: "Invite.dc.html" })],
  body: [
    tabs(["Подрядчики", "Материалы: ведомость", "Заявки · 3", "Заказы и поставки · 5"], 0),
    card([tbl([{ h: "Подрядчик", w: 26 }, { h: "Версия", w: 10 }, { h: "Цена", w: 14, right: true }, { h: "К смете", w: 12, right: true }, { h: "Срок", w: 10, right: true }, { h: "Состояние", w: 16 }, { h: "", w: 12, right: true }], [
      ["ООО «ЭлектроМонтаж»", mono("v1.4"), mono("5 100 $"), `<span style="color: ${C.dangerInk}">${mono("+ 8,9 %", C.dangerInk)}</span>`, mono("21 дн."), badge("Цена подана", "info"), btn("Выбрать", "secondary", { sm: true })],
      ["ИП Саттаров", mono("v1.4"), mono("4 750 $"), mono("+ 1,4 %"), mono("28 дн."), badge("Цена подана", "info"), btn("Выбрать", "primary", { sm: true })],
      ["«Свет и Сила»", mono("v1.3"), mono("4 600 $"), mono("− 1,8 %"), mono("25 дн."), badge("Цена по старой версии", "attention", "refresh-cw"), btn("Запросить заново", "quiet", { sm: true })],
    ], { minW: 860 }), row(8, [origin("code", "Смета по пакету: 4 684 $"), origin("ai", "ИИ-ГИП предлагает ИП Саттаров"), spacer(), btn("Проверить предложение", "secondary", { sm: true, href: "AiProposal.dc.html" })], "flex-wrap: wrap")], { title: "Электрика", meta: badge("3 ответа из 3", "ok") }),
    card([tbl([{ h: "Подрядчик", w: 26 }, { h: "Версия", w: 10 }, { h: "Цена", w: 14, right: true }, { h: "К смете", w: 12, right: true }, { h: "Срок", w: 10, right: true }, { h: "Состояние", w: 16 }, { h: "", w: 12, right: true }], [
      ["ИП Ким", mono("v1.2"), mono("7 900 $"), mono("+ 6,1 %"), mono("26 дн."), badge("Цена подана", "info"), btn("Выбрать", "secondary", { sm: true })],
      ["«ТеплоДом»", mono("v1.2"), "<br>", "<br>", "<br>", badge("Ждём 5 дней", "danger"), btn("Напомнить", "quiet", { sm: true })],
    ], { minW: 860 })], { title: "Отопление и вода", meta: badge("1 ответ из 2", "attention") }),
  ],
}));

board("Procurement", "Закупка: заявки, заказы, поставки", "supply", 1360, shell({
  object: { stage: 5 }, role: "Снабжение", active: "supply", counts: { supply: 2 }, title: "Закупка",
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
