// Polish after Cycle 3 (docs/audits/2026-12-21_cycle3_review.md): irreversible steps only at a computer (Ш3),
// one page for the explanations taken off working screens (Ш2), the warning before the portal restarts (К10),
// and work on the model on one's own computer (К11).
import { C, TS, badge, board, btn, card, col, field, fileRow, house, kv, listRow, mono, notice, origin, phone, plainPage, row, sheet, shell, spacer, tbl, tx } from "./lib.mjs";

const P = (file, title, html) => board(file, title, "phone", 390, html, { fixed: true });

// One block instead of the button of an irreversible step on a screen narrower than 768 px.
const atComputer = (what, why) =>
  card([
    notice("info", `${what} — за компьютером`, why),
    btn("Отправить ссылку себе", "primary", { block: true, icon: "send" }),
    btn("Скопировать ссылку", "quiet", { block: true, icon: "copy" }),
    tx("caption", "Ссылка придёт в уведомления портала и в Telegram, если он подключён.", C.ink2),
  ], { pad: 16, gap: 12 });

const cond = (text, ok, note = "") =>
  listRow(tx("label", text) + (note ? tx("bodySm", note, C.ink2) : ""), badge(ok ? "Готово" : "Не готово", ok ? "ok" : "attention"));

P("PhoneGate", "Ворота на телефоне: отправка — за компьютером", phone({
  back: "PhoneToday", title: "Ворота 3: «Проект»", sub: "Итог стадии",
  body: [
    atComputer("Отправка пакета", "Отправка замораживает версию пакета: проверьте его на большом экране."),
    card([
      cond("Все задания стадии допущены", true),
      cond("Пакеты документов свежие", true),
      cond("Нет открытых замечаний стадии", false, "Открыто 1: № 12"),
      cond("Нормы стадии проверены", false, "2 нормы ждут ссылки"),
    ], { title: "Условия ворот", pad: 16, gap: 0 }),
    card([
      fileRow("Архитектурные решения", "v3 · допущено", badge("В пакете", "ok")),
      fileRow("Электрика", "v1.4 · допущено", badge("В пакете", "ok")),
      fileRow("Отчёт об увязке разделов", "v1 · допущено", origin("ai", "Черновик ИИ-ГИП")),
    ], { title: "Пакет для проверяющих", pad: 16, gap: 0 }),
    card([
      listRow(tx("label", "Заказчик") + tx("bodySm", "Азиз Рахимов", C.ink2), badge("Ждёт пакет", "neutral", false)),
      listRow(tx("label", "Независимый контроль") + tx("bodySm", "Человека в команде нет", C.ink2), badge("Решает ГИП", "attention", false), { last: true }),
    ], { title: "Кто подписывает снаружи", pad: 16, gap: 0 }),
  ],
}));

P("PhonePackage", "Пакет на телефоне: допуск — за компьютером", phone({
  back: "PhoneToday", title: "Электрика", sub: "Версия v1.4 · черновик",
  body: [
    atComputer("Допуск версии", "Допущенная версия войдёт в пакет стадии: проверьте чертежи на большом экране."),
    card([
      fileRow("Задание и запрос цены", "PDF · 6 листов", btn("Открыть", "secondary", { sm: true })),
      fileRow("Рабочие чертежи", "PDF · 9 листов", btn("Открыть", "secondary", { sm: true })),
      fileRow("Схемы и привязки", "PDF · 4 листа", btn("Открыть", "secondary", { sm: true })),
      fileRow("Ведомость материалов", "86 позиций", btn("Открыть", "secondary", { sm: true })),
    ], { title: "Состав пакета", pad: 16, gap: 0 }),
    btn("Замечание по пакету", "secondary", { block: true, icon: "message-square" }),
  ],
}));

const help = (title, lines) => card(lines.map((l) => tx("body", l, C.ink)), { title, gap: 8 });
board("Help", "Как это устроено: справка одной страницей", "project", 1360, shell({
  active: null, title: "Как это устроено",
  sub: "Правила работы на объекте. На рабочих экранах их нет, чтобы не мешать работе.",
  body: [
    row(24, [
      col(24, [
        help("Стадии и ворота", [
          "У объекта восемь стадий, от «Обращения» до «Гарантии». Из стадии выходят через ворота: условия проверяет расчёт, итог подписывает внешняя сторона.",
          "Отправленный пакет заморожен. Изменится документ — пакет станет «Устарел», и подписывать нужно новую версию.",
        ]),
        help("Задание", [
          "Любая работа — задание из восьми шагов: задание, исходные, работа, результат, расчёт, проверка, пакет, подпись.",
          "Внутри фирмы результат допускают. Свой результат не допускают, если в команде есть кто-то ещё.",
        ]),
        help("Кто допускает и кто подписывает", [
          "«Допущено» — решение внутри фирмы. «Подписано» и «Утверждено» — только после подписи снаружи: заказчика, независимого контроля, экспертизы или органа.",
          "Узлы конструкций, газа и электробезопасности подписывает инженер с правом подписи.",
        ]),
        help("Шаблон объекта", [
          "Стадии, ворота, задания, нормы и постоянные поручения объекта записаны в файле шаблона. Его правят как данные, портал читает правку сам.",
          "Правку с ошибкой портал не принимает и работает по прежней версии. ГИП видит причину над страницей, пока файл не исправлен.",
        ]),
      ], "flex: 1 1 480px; min-width: 0"),
      col(24, [
        help("Когда человека нет", [
          "Отсутствие человека работу не останавливает. За сторону, за которой в команде никого нет, решает ГИП. В истории так и записано: «за сторону: человека нет».",
        ]),
        help("ИИ-ГИП", [
          "Готовит черновики, сверки и сводки по поручению. Результат допускает тот, кто поручил.",
          "Не меняет модель, документы и деньги сам, не подписывает за инженера и не пишет от вашего имени.",
        ]),
        help("Кто не работает в портале", [
          "Такой участник остаётся в команде. Его ответы вносит уполномоченный: с пометкой, чьё это, кто внёс и как получено.",
        ]),
        help("Чей ход", [
          "Ход по замечанию и заданию передают только стороне, за которой есть человек. Ход у вас — дело в «Моих делах».",
        ]),
      ], "flex: 1 1 480px; min-width: 0"),
    ], "align-items: flex-start; flex-wrap: wrap"),
  ],
}));

board("Restart", "Предупреждение перед перезапуском портала", "map", 1360, shell({
  active: "today", title: "Мои дела", sub: "Понедельник, 21 декабря",
  body: [
    notice("attention", "Портал перезапустится в 18:30, на полминуты", "Сохраните то, что вводите: страница перезагрузится.", btn("Понятно", "quiet", { sm: true })),
    tx("bodySm", "Полоса стоит над страницей у всех, кто сейчас в портале, с момента, когда готово обновление. Перезапуск ждёт, пока никто не работает; время на полосе — крайний срок.", C.ink2),
    card([tx("bodySm", "Остальная страница без изменений.", C.ink3)], { pad: 32 }),
  ],
}));

// К2: an edit of the object template the portal could not read. The portal keeps working by the version
// it read last; the one who leads the object sees why, until the file reads again.
board("TemplateRefused", "Правка шаблона объекта не принята", "map", 1360, shell({
  active: "today", title: "Мои дела", sub: "Понедельник, 21 декабря",
  body: [
    notice("attention", "Правка шаблона объекта не принята",
      `В файле ошибка: строка 212 — пропущена запятая или кавычка. Портал работает по прежней версии шаблона, от 21 декабря, 14:05. Исправьте файл — полоса уйдёт сама.<div style="margin-top: 8px">${mono("templates/objects/private_house.json", C.ink2)} <span style="color: ${C.ink2}">· изменён сегодня в 16:40</span></div>`),
    tx("bodySm", "Полосу видит только ГИП, на всех страницах, пока файл не читается: убрать её кнопкой нельзя. Остальные работают как раньше — стадии, ворота, задания и постоянные поручения идут по прежней версии.", C.ink2),
    card([
      tx("bodySm", "Причину портал пишет словами. Ещё три примера:", C.ink2),
      notice("attention", "Правка шаблона объекта не принята", "Стадия «Проект» называет условие ворот «budget_ok», которого портал не знает. Если условие новое, портал нужно обновить. Портал работает по прежней версии шаблона, от 21 декабря, 14:05."),
      notice("attention", "Правка шаблона объекта не принята", "Норма «Пожарные расстояния до соседних домов» отмечена «Проверено» без ссылки на документ. Портал работает по прежней версии шаблона, от 21 декабря, 14:05."),
      notice("attention", "Файл шаблона объекта не найден", "Файл удалён или переименован сегодня в 16:40. Портал работает по прежней версии шаблона, от 21 декабря, 14:05. Верните файл на место."),
    ], { title: "Другие причины", gap: 12 }),
    card([
      listRow(tx("label", "Правка шаблона объекта не принята") + tx("bodySm", "KRK-004 · в файле ошибка, портал работает по прежней версии · 16:40", C.ink2), btn("Открыть", "secondary", { sm: true }), { last: true }),
      tx("caption", "Одно сообщение на одну правку файла — ГИПу, в «Уведомлениях» и в Telegram, если он привязан. «Открыть» ведёт на «Обзор» объекта, полоса там же.", C.ink2),
    ], { title: "То же в «Уведомлениях»", gap: 8 }),
  ],
}));

const modelBody = (panel) => [
  row(24, [
    `<div style="flex: 1 1 560px; min-width: 0">${house({})}</div>`,
    `<div style="flex: 0 1 380px; min-width: 0; display: flex; flex-direction: column; gap: 24px">${panel}</div>`,
  ], "align-items: flex-start; flex-wrap: wrap"),
];

const editorCard = card([
  tx("bodySm", "Нужен редактор Pascal на вашем компьютере, той же версии, что на сервере (1.1.6).", C.ink),
  btn("Как установить и выгрузить файл", "quiet", { sm: true, icon: "book-open" }),
  tx("bodySm", "Вернуть: выгрузите проект из редактора файлом и нажмите «Вернуть с правкой».", C.ink2),
], { title: "Редактор у себя", gap: 8 });

board("ModelTake", "Модель: взять проект на правку", "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(
    card([
      kv([["Версия проекта", mono("22")], ["На правке", "Никто"]]),
      tx("bodySm", "Портал откроет редактор на вашем компьютере и передаст в него проект этой версии. В редакторе подтвердите, что берёте его.", C.ink2),
      btn("Взять на правку", "primary", { block: true, icon: "download" }),
      tx("caption", "Берёт тот, кто ведёт объект или раздел дизайна. В портале с проектом продолжают работать.", C.ink2),
    ], { title: "Правка у себя", gap: 12 }) + editorCard,
  ),
}));

board("ModelCheckout", "Модель: проект на правке у вас", "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(
    card([
      kv([["Версия проекта", mono("22")], ["На правке", "Вы · с 14:20"]]),
      notice("info", "Пока проект у вас, его могут менять и в портале", "При возврате портал сверит обе правки и покажет, где они совпали."),
      // after a reload or when the editor was not running: a fresh link to the same project
      btn("Открыть проект в редакторе ещё раз", "quiet", { block: true, icon: "external-link" }),
      btn("Вернуть с правкой", "primary", { block: true, icon: "upload" }),
      btn("Снять с правки без изменений", "quiet", { block: true }),
    ], { title: "Правка у себя", gap: 12 }) + editorCard,
  ),
}));

board("ModelReturn", "Модель: что войдёт после возврата", "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(card([tx("bodySm", "Проект на правке у вас с 14:20.", C.ink2)], { title: "Правка у себя" })),
  overlay: sheet("Вернуть с правкой", [
    field("Файл проекта", "scene_2026-12-21.json · 0,9 МБ"),
    tx("bodySm", "Сравнено с версией 22, которую вы брали.", C.ink2),
    card([
      listRow(tx("label", "Мебель, свет, отделка") + tx("bodySm", "6 изменений: Предмет «Диван» в помещении «Гостиная» — передвинуто или изменено; Предмет «Кресло» в помещении «Гостиная» — добавлено; Стена в помещении «Спальня» — отделка или название; Потолок в помещении «Гостиная» — отделка или название, и ещё 2", C.ink2), badge("Войдут новой версией", "ok")),
      listRow(tx("label", "Стены и проёмы") + tx("bodySm", "2 изменения: Окно в помещении «Спальня» — ширина 1200 → 1400 мм; Стена в помещении «Кухня» — сдвинута на 200 мм", C.ink2), badge("Станут замечаниями", "attention"), { last: true }),
    ], { pad: 16, gap: 0 }),
    notice("attention", "Размеры в модель не войдут", "По каждому изменению стен и проёмов откроется замечание «было → станет». Решает ГИП."),
    // the stock editor does not put colours made at home into its file
    notice("attention", "Свой цвет не войдёт", "Потолок в помещении «Спальня»: цвет создан у вас, а редактор не кладёт такие цвета в файл. Здесь останется отделка из портала. Чтобы вошла, покрасьте цветом из библиотеки редактора."),
    tx("bodySm", "После возврата портал заново посчитает ведомость по модели и переснимет черновые фото комнат.", C.ink2),
  ], [btn("Отмена", "secondary"), btn("Вернуть", "primary", { icon: "upload" })], "Портал сверит файл с выданной версией"),
}));

// what the same sheet says once the return is written: what entered, what became issues, what did not enter
board("ModelReturnDone", "Модель: правка вернулась", "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(card([kv([["Версия проекта", mono("23")], ["На правке", "Никто"]])], { title: "Правка у себя" })),
  overlay: sheet("Вернуть с правкой", [
    notice("ok", "Правка вернулась", "Новая версия проекта: 23. Вошло: 6 изменений. Открыто замечаний о стенах и проёмах: 2, решает ГИП. Черновые фото комнат переснимаются."),
    notice("attention", "Не нашлось места", "Предмет «Полка» в помещении «Кухня»: стены или предмета, на котором это стоит, в проекте портала нет."),
    notice("attention", "Свой цвет не вошёл", "Потолок в помещении «Спальня»: здесь осталась отделка из портала."),
    `<a style="${TS.bodySm}; color: ${C.brand}; text-decoration: underline">Открыть замечания</a>`,
    row(8, [spacer(), btn("Готово", "primary")]),
  ], [], "Портал сверит файл с выданной версией"),
}));

board("ModelReturnConflict", "Модель: проект менялся, пока был у вас", "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(card([tx("bodySm", "Проект на правке у вас с 14:20.", C.ink2)], { title: "Правка у себя" })),
  overlay: sheet("Вернуть с правкой", [
    field("Файл проекта", "scene_2026-12-21.json · 0,9 МБ"),
    // the editor keeps no record of who changed what: the number of the version is what is known
    notice("attention", "Проект менялся, пока был у вас", "Сейчас в портале версия 23. Ваши правки лягут поверх неё."),
    card([
      listRow(tx("label", "Предмет «Кресло» в помещении «Гостиная»") + tx("bodySm", "У вас: передвинуто или изменено. В портале: убрано.", C.ink2), row(8, [btn("Ваше", "secondary", { sm: true }), btn("Из портала", "quiet", { sm: true })])),
      listRow(tx("label", "Ещё 5 изменений") + tx("bodySm", "Не пересекаются с версией 23", C.ink2), badge("Войдут новой версией", "ok"), { last: true }),
    ], { pad: 16, gap: 0 }),
  ], [btn("Отмена", "secondary"), btn("Вернуть", "primary", { icon: "upload" })], "Портал сверит файл с выданной версией"),
}));

// Ш4: the team on 19″ and 13″ screens — what a person does goes under their name, the count of tasks goes away,
// the explanations go to «Как это устроено».
board("TeamNarrow", "Команда на экране 13″ (1280 × 720)", "project", 1280, shell({
  active: "team", title: "Команда", sub: "Кто работает на объекте, в каких разделах и с каким доступом.",
  actions: [btn("Добавить участника", "primary", { icon: "user-plus" })],
  body: [
    tbl([{ h: "Участник", w: 36 }, { h: "Разделы", w: 24 }, { h: "Доступ", w: 28 }, { h: "", w: 12, right: true }], [
      [tx("label", "Рустам Каримов") + tx("bodySm", "ГИП", C.ink2), "Весь объект", "Ведёт объект", btn("Изменить", "quiet", { sm: true })],
      [tx("label", "Дильшод Юсупов") + tx("bodySm", "Электрик-проектировщик", C.ink2), "Электрика", "Ведёт раздел", btn("Изменить", "quiet", { sm: true })],
      [tx("label", "Олег Ли") + tx("bodySm", "Независимый контроль", C.ink2), "Стройка", row(8, ["Проверяет", origin("signed", "Подписывает")], "flex-wrap: wrap"), btn("Изменить", "quiet", { sm: true })],
      [tx("label", "Азиз Рахимов") + tx("bodySm", "Заказчик", C.ink2), "—", origin("proxy", "Подписи вносит ГИП"), btn("Изменить", "quiet", { sm: true })],
    ]),
    row(8, [spacer(), btn("Как это устроено", "quiet", { sm: true, icon: "book-open" })]),
  ],
}));

// A result the ГИП entered and admitted for a section nobody answers for: the record says so,
// in the assignment and in «Документы». With a person in the section nothing changes.
const resultLine = (v, mark, line, admitted, extra = "", last = false) => col(8, [
  row(8, [mono(v), mark, tx("bodySm", line, C.ink2)], "flex-wrap: wrap"),
  ...(extra ? [row(8, [extra], "flex-wrap: wrap")] : []),
  tx("bodySm", admitted, C.ink2),
], last ? "" : `padding-bottom: 16px; border-bottom: 1px solid ${C.line}`);

board("AdmittedAlone", "Запись о допуске: в разделе нет человека", "project", 1360, shell({
  active: "tasks", title: "Электрика", sub: "Задание стадии «Проект»",
  body: [
    card([
      resultLine("v1", origin("admit", "Допущен"), "сдан 22 дек, 08:12",
        "допустил Рустам Каримов 22 дек, 08:14", origin("proxy", "Внёс и допустил ГИП: в разделе «Электрика» нет человека"), true),
    ], { title: "Результат: в разделе нет человека", gap: 16 }),
    card([
      resultLine("v1", origin("admit", "Допущен"), "сдан 22 дек, 08:12 · сделал Дильшод Юсупов",
        "допустил Рустам Каримов 22 дек, 08:14", "", true),
    ], { title: "Результат: в разделе есть человек (как сейчас)", gap: 16 }),
    card([
      listRow(tx("label", "Рустам Каримов") + tx("bodySm", "Допустил результат, который сам внёс за раздел «Электрика»: человека в разделе нет.", C.ink2), tx("bodySm", "22 дек, 08:14", C.ink2), { last: true }),
    ], { title: "История", gap: 0 }),
    tbl([{ h: "Документы → Результаты заданий", w: 30 }, { h: "Сделал", w: 20 }, { h: "Допустил", w: 50 }], [
      [tx("label", "Электрика ") + mono("v1"), "Нет человека", origin("proxy", "Внёс и допустил ГИП Рустам Каримов")],
      [tx("label", "Отопление и вода ") + mono("v1"), "Дильшод Юсупов", origin("admit", "Допустил Рустам Каримов")],
    ]),
  ],
}));

// Files of the model for a person's own programs. Pascal keeps its own way there and back
// («Правка у себя»); from Blender and FreeCAD only pictures and sheets come back.
const fileLine = (name, text, action, last = false) =>
  listRow(tx("label", name) + tx("bodySm", text, C.ink2), action, { last });
const modelFiles = (blender) => card([
  blender,
  fileLine("Дом для FreeCAD (IFC)", "Старый дом по обмерам, 0,5 МБ", btn("Скачать", "secondary", { sm: true, icon: "download" })),
  fileLine("Участок для FreeCAD (IFC)", "Новый дом, сауна и участок, концепция, 1,9 МБ", btn("Скачать", "secondary", { sm: true, icon: "download" }), true),
  tx("bodySm", "Рендер верните в «Виды», чертёж или файл — результатом своего задания. Размеры дома меняются только через замечание.", C.ink2),
], { title: "Файлы для своих программ", gap: 8 });

for (const [file, title, blender] of [
  ["ModelFiles", "Модель: файлы для Blender и FreeCAD", fileLine("Модель для Blender (GLB)", "Дом с мебелью и светом. Портал соберёт файл за 2–5 минут", btn("Собрать", "secondary", { sm: true }))],
  ["ModelFilesWork", "Модель: файл для Blender собирается", fileLine("Модель для Blender (GLB)", "Собирается из версии 22. Страницу можно закрыть", badge("В работе", "info"))],
  ["ModelFilesReady", "Модель: файл для Blender готов", fileLine("Модель для Blender (GLB)", "Версия 22, собран сегодня в 14:20, 6 МБ", btn("Скачать", "secondary", { sm: true, icon: "download" }))],
  ["ModelFilesFailed", "Модель: файл для Blender не собрался", fileLine("Модель для Blender (GLB)", "Не собрался: сервер занят. Попробуйте позже", btn("Собрать", "secondary", { sm: true }))],
  ["ModelFilesOld", "Модель: проект изменился после сборки файла", fileLine("Модель для Blender (GLB)", "Собран из версии 22, а сейчас 23", btn("Собрать заново", "secondary", { sm: true }))],
]) board(file, title, "project", 1360, shell({
  role: "Дизайнер", active: "model", title: "Модель", sub: "Нажмите на окно или дверь на плане, чтобы увидеть размеры и предложить изменение.",
  body: modelBody(card([
    kv([["Версия проекта", mono(file === "ModelFilesOld" ? "23" : "22")], ["На правке", "Никто"]]),
    btn("Взять на правку", "primary", { block: true, icon: "download" }),
  ], { title: "Правка у себя", gap: 12 }) + modelFiles(blender)),
}));
