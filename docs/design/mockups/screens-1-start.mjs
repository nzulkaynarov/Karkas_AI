// Page 1: sign-in, the portfolio of objects, a new object, my work across objects, people and access.
import { C, STAGES, badge, board, btn, cabinet, card, check, col, field, figure, grid, listRow, mono, notice, person, row, sheet, shell, spacer, split, tabs, tbl, turn, tx, who } from "./lib.mjs";

board("Login", "Вход по приглашению", "start", 1360, cabinet({
  body: [`<div style="height: 32px"></div>`, card([
    tx("display", "Вас пригласили в объект", C.ink, "", "h1"),
    tx("body", "Рустам Каримов приглашает вас как прораба объекта «Дом на Садовой». Ссылка личная и действует 7 дней.", C.ink2),
    field("Как к вам обращаться", "Бахтиёр Назаров"),
    field("Телефон для входа", "+998 90 123 45 67", { hint: "На этот номер придёт код. Пароль запоминать не нужно." }),
    btn("Получить код и войти", "primary", { block: true, href: "MyWork.dc.html" }),
    tx("bodySm", "Уже входили с этого устройства? Портал узнает вас сам.", C.ink2),
  ], { pad: 32, gap: 20 })],
}));

const objCard = (code, name, stage, client, sum, wait, href) => card([
  row(8, [mono(code, C.ink2), spacer(), wait ? turn(`Ждёт вас · ${wait}`) : badge("Без задержек", "ok")], "flex-wrap: wrap"),
  `<a href="${href}" style="text-decoration: none">${tx("h3", name, C.brand, "", "h3")}</a>`,
  tx("bodySm", client, C.ink2),
  `<div style="display: flex; gap: 4px" role="img" aria-label="Стадия ${stage + 1} из 7: ${STAGES[stage]}">${STAGES.map((_, i) => `<span style="flex: 1 1 0; height: 6px; border-radius: 999px; background: ${i < stage ? C.ok : i === stage ? C.brand : C.line}"></span>`).join("")}</div>`,
  row(8, [tx("label", `Стадия ${stage + 1} из 7 · ${STAGES[stage]}`), spacer(), mono(sum)], "flex-wrap: wrap"),
], { gap: 12 });
const objects = (overlay = "", minH) => shell({
  minH, object: null, active: "objects", counts: { mywork: 4 }, crumbs: ["Объекты"], title: "Объекты", overlay,
  sub: "Все объекты компании. Текущие идут по стадиям, завершённые лежат в архиве со всеми документами.",
  actions: [btn("Новый объект", "primary", { icon: "plus", href: "NewObject.dc.html" })],
  body: [
    tabs(["Текущие · 4", "Архив · 9"], 0),
    grid(3, 24, [
      objCard("KRK-004", "Дом на Садовой", 1, "Азиз Рахимов · 148 м² · одноэтажный", "42 457 $", 2, "Overview.dc.html"),
      objCard("KRK-003", "Гостевой дом у канала", 2, "Семья Юлдашевых · 86 м²", "27 900 $", 1, "Overview.dc.html"),
      objCard("KRK-002", "Дом с мастерской", 4, "Марина Цой · 210 м² · два этажа", "96 300 $", 1, "Overview.dc.html"),
      objCard("KRK-001", "Летняя кухня и баня", 5, "Тахир Умаров · 64 м²", "18 650 $", 0, "Overview.dc.html"),
    ]),
    tx("h2", "Недавно в архиве", C.ink, "", "h2"),
    tbl([{ h: "Код", w: 10 }, { h: "Объект", w: 30 }, { h: "Заказчик", w: 20 }, { h: "Сдан", w: 14 }, { h: "Итог", w: 12, right: true }, { h: "", w: 14, right: true }], [
      [mono("KRK-A09"), "Дом в предгорье, 132 м²", "Игорь Пак", "ноябрь 2026", mono("71 240 $"), btn("Взять за основу", "quiet", { sm: true })],
      [mono("KRK-A08"), "Беседка и навес для машины", "Саида Ахмедова", "сентябрь 2026", mono("9 800 $"), btn("Взять за основу", "quiet", { sm: true })],
    ], { dense: true }),
  ],
});
board("Objects", "Объекты: текущие и архив", "start", 1360, objects());
board("NewObject", "Новый объект (боковая панель)", "start", 1360, objects(sheet("Новый объект", [
  field("Название", "Дом на Садовой"),
  row(12, [field("Код", "KRK-004", { mono: true, hint: "Присвоен автоматически", extra: "flex: 1 1 120px" }), field("Площадь, м²", "148", { mono: true, extra: "flex: 1 1 120px" })], "align-items: flex-start"),
  field("Адрес", "Ташкентская область, ул. Садовая, 14"),
  field("Заказчик", "Азиз Рахимов", { hint: "Приглашение в кабинет отправите на стадии «Согласование»" }),
  field("С чего начать", ["Пустой объект", "Шаблон: одноэтажный дом", "По образцу: KRK-A09 Дом в предгорье"], { kind: "select", hint: "Шаблон даёт состав разделов, пакеты документов и типовые цены" }),
  field("ГИП объекта", ["Рустам Каримов"], { kind: "select" }),
  notice("info", "Что будет дальше", "Объект откроется на стадии «Обмер». Загрузите обмеры и фото в «Исходные», затем пригласите команду."),
], [btn("Отмена", "secondary", { href: "Objects.dc.html" }), btn("Создать объект", "primary", { href: "Passport.dc.html" })], "Стадия 1 из 7 · Обмер"), 1000));

board("MyWork", "Мои дела: по всем объектам", "start", 1360, shell({
  object: null, active: "mywork", counts: { mywork: 4 }, crumbs: ["Мои дела"], title: "Мои дела",
  sub: "Понедельник, 21 декабря. Всё, что ждёт вашего хода, по всем объектам.",
  body: split([
    card([
      listRow(row(8, [turn(), mono("KRK-004", C.ink2)]) + tx("label", "Замечание № 12: решение по окну О8") + tx("bodySm", "Прораб предлагает 1400 мм вместо 1200. Конструктор проверяет перемычку.", C.ink2), btn("Открыть", "secondary", { sm: true, href: "Issue.dc.html" })),
      listRow(row(8, [turn(), mono("KRK-004", C.ink2)]) + tx("label", "Замечание № 11: высота розеток у острова") + tx("bodySm", "Вопрос электрика, ждёт с вчерашнего дня.", C.ink2), btn("Открыть", "secondary", { sm: true, href: "Issue.dc.html" })),
      listRow(row(8, [turn(), mono("KRK-003", C.ink2)]) + tx("label", "Заказчик просит изменить КП № 2") + tx("bodySm", "«Уберите тёплый пол на веранде, пересчитайте».", C.ink2), btn("Открыть", "secondary", { sm: true, href: "Offer.dc.html" })),
      listRow(row(8, [turn(), mono("KRK-002", C.ink2)]) + tx("label", "Приёмка: скрытые работы, электрика 1 этажа") + tx("bodySm", "Прораб предъявил, нужен авторский надзор до закрытия стен.", C.ink2), btn("Открыть", "secondary", { sm: true, href: "Acceptance.dc.html" }), { last: true }),
    ], { title: "Ждёт вас", meta: badge("4", "attention", false), gap: 0 }),
    card([
      listRow(tx("label", "KRK-004 · подпись конструктора по перемычке О8") + tx("bodySm", "Тимур Алиев · обещал до завтра", C.ink2), badge("1 день", "neutral")),
      listRow(tx("label", "KRK-002 · цена на окна от двух поставщиков") + tx("bodySm", "Нодира Саидова · срок сегодня", C.ink2), badge("Срок сегодня", "attention")),
      listRow(tx("label", "KRK-003 · ответ заказчика по плитке") + tx("bodySm", "Семья Юлдашевых · ждём 4 дня", C.ink2), badge("4 дня", "danger"), { last: true }),
    ], { title: "Вы ждёте других", gap: 0 }),
  ], [
    card([figure("Объектов в работе", "4"), figure("Ждёт вашего хода", "4", "самое старое: 1 день"), figure("Оплаты на этой неделе", "12 525 $", "KRK-002, этап «Инженерные сети»")], { title: "Сегодня" }),
    card([
      listRow(tx("label", "KRK-004 · Электрика v1.4") + tx("bodySm", "Подрядчик подтвердил получение", C.ink2)),
      listRow(tx("label", "KRK-002 · этап «Кровля» принят") + tx("bodySm", "Олег Ли, надзор · вчера", C.ink2)),
      listRow(tx("label", "KRK-001 · акт сдачи подписан") + tx("bodySm", "Тахир Умаров · 19 декабря", C.ink2), "", { last: true }),
    ], { title: "Что изменилось", gap: 0 }),
  ]),
}));

const people = (overlay = "", minH) => shell({
  minH, object: null, active: "people", counts: { mywork: 4 }, crumbs: ["Люди и доступ"], title: "Люди и доступ", overlay,
  sub: "Кто работает с компанией и в каких объектах. Доступ даётся приглашением и снимается одним нажатием.",
  actions: [btn("Пригласить", "primary", { icon: "user-plus", href: "People.dc.html" })],
  body: [
    tabs(["Свои · 7", "Заказчики · 4", "Подрядчики · 6", "Приглашения · 2"], 0),
    tbl([{ h: "Человек", w: 24 }, { h: "Роль", w: 16 }, { h: "Раздел", w: 18 }, { h: "Объекты", w: 20 }, { h: "Был в портале", w: 12 }, { h: "", w: 10, right: true }], [
      [who("Рустам Каримов"), "Руководитель, ГИП", "Все", "Все объекты", "сейчас", btn("Изменить", "quiet", { sm: true })],
      [who("Дильшод Юсупов"), "Специалист раздела", "Электрика", `${mono("KRK-004")} ${mono("KRK-002")}`, "сегодня", btn("Изменить", "quiet", { sm: true })],
      [who("Елена Ким"), "Специалист раздела", "Отопление и вода", `${mono("KRK-004")} ${mono("KRK-003")}`, "вчера", btn("Изменить", "quiet", { sm: true })],
      [who("Тимур Алиев"), "Специалист раздела", "Конструкции · подпись инженера", "Все объекты", "сегодня", btn("Изменить", "quiet", { sm: true })],
      [who("Бахтиёр Назаров"), "Прораб", "Стройка", `${mono("KRK-004")} ${mono("KRK-002")}`, "сегодня", btn("Изменить", "quiet", { sm: true })],
      [who("Нодира Саидова"), "Снабжение", "Закупка", "Все объекты", "сегодня", btn("Изменить", "quiet", { sm: true })],
      [who("Олег Ли"), "Надзор", "Приёмка", mono("KRK-002"), "3 дня назад", btn("Изменить", "quiet", { sm: true })],
    ], { minW: 900 }),
  ],
});
board("People", "Люди и доступ", "start", 1360, people());
board("Invite", "Приглашение человека (боковая панель)", "start", 1360, people(sheet("Пригласить", [
  field("Имя", "Шухрат Исмаилов"),
  field("Телефон или почта", "+998 91 555 01 02"),
  field("Роль", ["Подрядчик", "Специалист раздела", "Прораб", "Снабжение", "Надзор", "Заказчик", "ГИП"], { kind: "select" }),
  field("Организация", "ООО «ЭлектроМонтаж»"),
  field("Объект", ["KRK-004 Дом на Садовой"], { kind: "select" }),
  field("Что открыть", ["Пакет «Электрика»"], { kind: "select", hint: "Подрядчик увидит только этот пакет и свои вопросы по нему" }),
  check("Просить подтвердить получение каждой версии", true),
  notice("info", "Приглашение уйдёт ссылкой", "Ссылка личная, действует 7 дней. Доступ можно снять в любой момент."),
], [btn("Отмена", "secondary", { href: "People.dc.html" }), btn("Отправить приглашение", "primary", { href: "People.dc.html" })]), 940));
