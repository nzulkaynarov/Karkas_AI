// Page 7: the phone — the foreman's day, the model, a new issue, a task, acceptance, the client's offer.
import { AI, C, STEPS, origin, stagebar, trio, badge, board, btn, card, check, col, diff, field, figure, fileRow, grid, house, kv, listRow, mono, notice, phone, progress, row, slot, spacer, tbl, turn, tx } from "./lib.mjs";

const P = (file, title, html) => board(file, title, "phone", 390, html, { fixed: true });

P("PhoneToday", "Прораб: сегодня", phone({
  role: "Прораб", tab: 0, title: "Сегодня", sub: "Понедельник, 21 марта · Дом на Садовой",
  body: [
    card([row(8, [origin("ai", "Сводка ИИ-ГИП")]), tx("bodySm", "Сегодня главное: протокол замера от электриков, иначе надзор не примет этап. Трубы тёплого пола приедут до 14:00.", C.ink), btn("Сказать или написать ИИ-ГИП", "secondary", { block: true, icon: "mic", sm: true })], { pad: 16, gap: 12 }),
    card([
      listRow(row(8, [turn()]) + tx("label", "Предъявить электрику к приёмке") + tx("bodySm", "Не хватает протокола от подрядчика", C.ink2), btn("Открыть", "secondary", { sm: true, href: "PhoneTask.dc.html" })),
      listRow(row(8, [turn()]) + tx("label", "Ответить на вопрос по штукатурке") + tx("bodySm", "Замечание № 20 · Рустам Каримов", C.ink2), btn("Открыть", "secondary", { sm: true }), { last: true }),
    ], { title: "Ждёт вас", pad: 16, gap: 0 }),
    card([
      listRow(tx("label", "Отопление: петли в гостиной") + tx("bodySm", "ИП Ким · до 25 марта", C.ink2), mono("40 %")),
      listRow(tx("label", "Поставка труб тёплого пола") + tx("bodySm", "«ТеплоСнаб» · сегодня до 14:00", C.ink2), badge("В пути", "info"), { last: true }),
    ], { title: "Сегодня на объекте", pad: 16, gap: 0 }),
    card([listRow(tx("label", "Электрика: вышла версия v1.5") + tx("bodySm", "Кабель над окном О8 смещён", C.ink2), badge("Новая", "info"), { last: true })], { title: "Что изменилось", pad: 16, gap: 0 }),
  ],
  sticky: [btn("Новое замечание с объекта", "primary", { block: true, icon: "camera", href: "PhoneIssueNew.dc.html" })],
}));

P("PhoneModel", "Модель и карточка элемента", phone({
  role: "Прораб", tab: 2, title: "Модель",
  body: [
    house({ hot: true }),
    card([
      row(8, [mono("О8"), tx("h3", "Окно, кухня", C.ink, "", "h3"), spacer(), badge("Замер", "ok")]),
      kv([["Ширина × высота", mono("1400 × 1500 мм")], ["Подоконник", mono("900 мм")], ["Стена", "Стена 3, газоблок 300"], ["Документ", "Общестрой v1.6"]], 2),
      btn("Предложить изменение", "primary", { block: true, icon: "pencil-ruler", href: "PhoneIssueNew.dc.html" }),
      btn("Вопрос по элементу", "secondary", { block: true, icon: "message-square" }),
    ], { pad: 16, gap: 12 }),
  ],
}));

P("PhoneIssueNew", "Новое замечание с объекта", phone({
  back: "PhoneToday", title: "Новое замечание",
  body: [
    card([row(8, [mono("О8"), tx("label", "Окно, кухня"), spacer(), btn("Сменить", "quiet", { sm: true })]), tx("bodySm", "Место выбрано на модели. Можно сменить или убрать.", C.ink2)], { pad: 16, gap: 4 }),
    field("Что случилось или что изменить", "Откос справа ушёл на 15 мм от вертикали, подоконник не встаёт.", { kind: "area", rows: 4 }),
    grid(3, 8, [slot("Фото 1", "1 / 1"), slot("Фото 2", "1 / 1"), `<button type="button" style="aspect-ratio: 1 / 1; border: 1px dashed ${C.lineStrong}; border-radius: 8px; background: ${C.surface}; color: ${C.brand}; font: inherit; font-size: 12px; font-weight: 500; cursor: pointer">Добавить фото</button>`]),
    btn("Надиктовать голосом", "secondary", { block: true, icon: "mic" }),
    field("Кому передать ход", ["Рустам Каримов · ГИП", "Тимур Алиев · Конструктор", "Дильшод Юсупов · Электрика"], { kind: "select" }),
    check("Это мешает продолжать работу", true, "Ответственный получит уведомление сразу"),
  ],
  sticky: [btn("Отправить замечание", "primary", { block: true })],
}));

P("PhoneTask", "Задание и фотоотчёт", phone({
  role: "Прораб", tab: 1, back: "PhoneToday", title: "Электрика: скрытые работы",
  body: [
    row(8, [badge("В работе", "info"), tx("bodySm", "ООО «ЭлектроМонтаж» · до 22 марта", C.ink2)], "flex-wrap: wrap"),
    progress(90, "Готовность"),
    card([fileRow("Чертежи", "v1.5 · действует", btn("Открыть", "secondary", { sm: true })), fileRow("Схемы и привязки", "v1.5 · действует", btn("Открыть", "secondary", { sm: true }))], { title: "Документы", pad: 16, gap: 0 }),
    card([check("Кабель по трассам из чертежа", true), check("Подрозетники на высотах из схемы", true), check("Кабель над окном О8 смещён", true), check("Протокол замера изоляции", false)], { title: "Проверить", pad: 16, gap: 12 }),
    card([grid(3, 8, [slot("Кухня", "1 / 1"), slot("Гостиная", "1 / 1"), slot("Щит", "1 / 1")]), btn("Снять фото", "secondary", { block: true, icon: "camera" })], { title: "Фотоотчёт · 12", pad: 16, gap: 12 }),
  ],
  sticky: [btn("Предъявить к приёмке", "off", { block: true }), tx("caption", "Отметьте все пункты проверки", C.ink2, "text-align: center")],
}));

P("PhoneAccept", "Надзор: приёмка на объекте", phone({
  role: "Надзор", tab: 1, back: "PhoneToday", title: "Приёмка: электрика",
  body: [
    notice("attention", "Стены нельзя закрывать до приёмки", "Предъявил Бахтиёр Назаров 20 марта."),
    card([
      listRow(tx("label", "Трассы кабеля") + tx("bodySm", "Чертежи v1.5, лист 3", C.ink2), badge("Соответствует", "ok")),
      listRow(tx("label", "Высоты подрозетников") + tx("bodySm", "Схемы v1.5, лист 2", C.ink2), badge("Соответствует", "ok")),
      listRow(tx("label", "Сопротивление изоляции") + tx("bodySm", "Протокол подрядчика", C.ink2), badge("Нет протокола", "danger"), { last: true }),
    ], { title: "Проверка", pad: 16, gap: 0 }),
    card([grid(3, 8, [slot("Кухня", "1 / 1"), slot("Гостиная", "1 / 1"), slot("Щит", "1 / 1")]), btn("Добавить своё фото", "secondary", { block: true, icon: "camera" })], { title: "Фото", pad: 16, gap: 12 }),
    field("Замечание", "Нет протокола замера изоляции.", { kind: "area", rows: 2 }),
  ],
  sticky: [btn("Вернуть с замечанием", "primary", { block: true }), btn("Принять этап", "off", { block: true })],
}));

P("PhoneClient", "Заказчик на телефоне: КП", phone({
  plain: true, who: "Азиз Рахимов",
  body: [
    `<div>${tx("caption", "КП № 1 · действует до 15 января 2027", C.ink2)}${tx("display", "50 099 $", C.ink, "margin-top: 4px", "h1")}${tx("bodySm", "Дом на Садовой, 148 м², под ключ без мебели и техники. Срок 5 месяцев.", C.ink2, "margin-top: 4px")}</div>`,
    card([
      listRow(tx("label", "Общестроительные работы"), mono("21 772 $")),
      listRow(tx("label", "Окна, двери, кухня"), mono("14 017 $")),
      listRow(tx("label", "Отопление и вода"), mono("8 783 $")),
      listRow(tx("label", "Электрика"), mono("5 527 $"), { last: true }),
    ], { title: "Состав", pad: 16, gap: 0 }),
    card([
      listRow(tx("label", "Аванс") + tx("bodySm", "При подписании договора", C.ink2), mono("15 030 $")),
      listRow(tx("label", "Коробка и кровля") + tx("bodySm", "После приёмки этапа", C.ink2), mono("15 030 $")),
      listRow(tx("label", "Инженерные сети") + tx("bodySm", "После приёмки этапа", C.ink2), mono("12 525 $")),
      listRow(tx("label", "Сдача") + tx("bodySm", "После акта сдачи", C.ink2), mono("7 514 $"), { last: true }),
    ], { title: "Как платить", pad: 16, gap: 0 }),
  ],
  sticky: [btn("Согласен, строим", "primary", { block: true }), btn("Прошу изменить", "secondary", { block: true })],
}));

P("PhoneExec", "Исполнитель: сдать результат", phone({
  plain: true, who: "ООО «ЭлектроМонтаж»",
  body: [
    `<div>${tx("caption", "KRK-004 · Дом на Садовой", C.ink2)}${tx("h2", "Электрика: скрытые работы", C.ink, "margin-top: 2px", "h1")}${tx("bodySm", "Шаг 4 из 6 · Результат · срок 22 марта", C.ink2, "margin-top: 2px")}</div>`,
    card([row(8, [badge("Исходные v1.5 получены", "ok")], "flex-wrap: wrap"), btn("Открыть чертежи", "secondary", { block: true, sm: true })], { pad: 16, gap: 12 }),
    card([check("Кабель проложен по трассам", true), check("Подрозетники на высотах из схемы", true), check("Протокол замера изоляции приложен", false, "Без него приёмка не пройдёт")], { title: "Чек-лист", pad: 16, gap: 12 }),
    card([grid(3, 8, [slot("Кухня", "1 / 1"), slot("Гостиная", "1 / 1"), slot("Щит", "1 / 1")]), btn("Снять фото", "secondary", { block: true, icon: "camera", sm: true }), btn("Приложить протокол", "secondary", { block: true, icon: "paperclip", sm: true })], { title: "Фото и файлы", pad: 16, gap: 12 }),
    card([trio(["bad", "Нет протокола"], ["ok", "Фото есть"], ["off", "Надзор"])], { pad: 16 }),
  ],
  sticky: [btn("Сдать на проверку", "off", { block: true })],
}));
