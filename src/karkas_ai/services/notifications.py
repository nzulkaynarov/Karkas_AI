"""Notifications (plan package 2.14).

One message per event to each person it concerns: the move came to you, a decision on your
issue, a new version of your section's documents, the summary of the day. Code notices the
events by comparing what it last saw of each object (a poll on the server, so every path
that moves the ball is covered and the message goes out within the minute); each person
chooses what comes and where to — the portal only, or also their Telegram chat, bound by a
one-time link to the object's bot. Each move of the ball is kept, so «answered within 24
hours» is counted from the data.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import (
    ai_routine_runs,
    ball_moves,
    issue_events,
    issues,
    notification_marks,
    notification_prefs,
    notifications,
    task_events,
    tasks,
)
from karkas_ai.models import (
    NotificationItem,
    NotificationPrefs,
    NotificationsView,
    TelegramState,
)
from karkas_ai.services import issue_store, team
from karkas_ai.services.auth import Principal, parse_tokens

logger = logging.getLogger(__name__)

KINDS = ("ball", "decisions", "documents", "digest")
OPEN_ISSUE = {"open", "proposed", "fixed"}
DECIDED_ISSUE = {"resolved", "rejected", "closed"}
#: A package of documents and the section whose work it carries.
PACKAGE_SECTIONS = {
    "PKG_01_Electrical": "D02_Electrical_Automation",
    "PKG_02_MEP_HVAC": "D03_MEP_HVAC_Plumbing",
    "PKG_03_Fabrication": "D04_Custom_Fabrication",
    "PKG_04_General_Works": "D01_Architecture_Layout",
}
LINK_CODE_TTL = timedelta(hours=1)
ANSWER_WINDOW = timedelta(hours=24)
MEASURE_PERIOD = timedelta(days=30)
TELEGRAM_TIMEOUT = 10.0


def _now() -> datetime:
    return datetime.now(UTC)


def person_key(principal: Principal) -> str:
    """Who a notification is for: a team member by id, a person from .env by role and name."""
    if principal.member_id is not None:
        return f"member:{principal.member_id}"
    return f"user:{principal.role}:{principal.name}"


def people(cfg: Settings) -> list[Principal]:
    """Everyone who works in the portal (the client's cabinet is a later cycle)."""
    try:
        env = [p for p in parse_tokens(cfg.auth_tokens).values() if p.role != "guest"]
    except Exception:  # a broken token list: members are still notified
        env = []
    seen: dict[str, Principal] = {}
    for p in [*env, *team.active_principals()]:
        seen.setdefault(person_key(p), p)
    return list(seen.values())


# --- Marks: what was last seen of each object --------------------------------------------


def _marks(kind: str) -> dict[str, str]:
    with transaction() as conn:
        return {
            r.ref: r.value
            for r in conn.execute(
                select(notification_marks.c.ref, notification_marks.c.value).where(
                    notification_marks.c.kind == kind
                )
            )
        }


def _set_mark(conn: Any, kind: str, ref: str, value: str) -> None:
    conn.execute(
        pg_insert(notification_marks)
        .values(kind=kind, ref=ref, value=value, changed_at=_now())
        .on_conflict_do_update(
            index_elements=["kind", "ref"], set_={"value": value, "changed_at": _now()}
        )
    )


def _since() -> datetime:
    """When notifications started on this object: what existed before is not news."""
    with transaction() as conn:
        conn.execute(
            pg_insert(notification_marks)
            .values(kind="notifier", ref="since", value=_now().isoformat())
            .on_conflict_do_nothing()
        )
        raw = conn.execute(
            select(notification_marks.c.value).where(
                notification_marks.c.kind == "notifier", notification_marks.c.ref == "since"
            )
        ).scalar_one()
    return datetime.fromisoformat(raw)


# --- Preferences -------------------------------------------------------------------------


def _prefs_row(person: str) -> dict[str, Any]:
    with transaction() as conn:
        conn.execute(pg_insert(notification_prefs).values(person=person).on_conflict_do_nothing())
        row = (
            conn.execute(select(notification_prefs).where(notification_prefs.c.person == person))
            .mappings()
            .one()
        )
    return dict(row)


def _all_prefs() -> dict[str, dict[str, Any]]:
    with transaction() as conn:
        return {r["person"]: dict(r) for r in conn.execute(select(notification_prefs)).mappings()}


def _wants(prefs: dict[str, dict[str, Any]], person: str, kind: str) -> bool:
    if kind == "ball":
        return True  # Э4: «the move came to you» cannot be switched off; only its channel
    row = prefs.get(person)
    defaults = {"ball": True, "decisions": True, "documents": True, "digest": False}
    return bool(row[kind]) if row else defaults[kind]


def save_prefs(principal: Principal, payload: NotificationPrefs) -> None:
    with transaction() as conn:
        conn.execute(
            pg_insert(notification_prefs)
            .values(person=person_key(principal))
            .on_conflict_do_nothing()
        )
        conn.execute(
            update(notification_prefs)
            .where(notification_prefs.c.person == person_key(principal))
            .values(
                channel=payload.channel,
                ball=True,
                decisions=payload.decisions,
                documents=payload.documents,
                digest=payload.digest,
                updated_at=_now(),
            )
        )


# --- Making notifications ----------------------------------------------------------------


@dataclass
class _Event:
    key: str
    kind: str
    title: str
    body: str
    link: str


def _notify(persons: list[str], event: _Event) -> int:
    """One message per event to each person; a second call for the same event adds nothing."""
    if not persons:
        return 0
    made = 0
    with transaction() as conn:
        for person in persons:
            made += (
                conn.execute(
                    pg_insert(notifications)
                    .values(
                        person=person,
                        event=event.key,
                        kind=event.kind,
                        title=event.title,
                        body=event.body,
                        link=event.link,
                    )
                    .on_conflict_do_nothing(index_elements=["person", "event"])
                ).rowcount
                or 0
            )
    return made


def send_to_self(principal: Principal, link: str, title: str) -> None:
    """A link to this portal the person sends themselves to open at a computer (plan Ш3).

    It lands in their notifications and goes to Telegram with the next pass, when bound.
    """
    if not link.startswith("/") or link.startswith("//") or "\\" in link:
        raise ValueError("Ссылка должна вести на страницу портала.")
    _notify(
        [person_key(principal)],
        _Event(
            key=f"self:{_now():%Y%m%dT%H%M%S.%f}",
            kind="self",
            title=f"Открыть за компьютером: {title.strip()}",
            body="Вы отправили эту ссылку себе с телефона.",
            link=link,
        ),
    )


def _receivers(
    everyone: list[Principal], prefs: dict[str, dict[str, Any]], kind: str, party: str
) -> list[str]:
    return [
        person_key(p)
        for p in everyone
        if party in issue_store.principal_parties(p) and _wants(prefs, person_key(p), kind)
    ]


def _balls(everyone: list[Principal], prefs: dict[str, dict[str, Any]], since: datetime) -> None:
    """The move came to someone: one message to each person of that party."""
    # The number of moves so far tells a new move to the same party (a result returned)
    # from no move at all, even when both happened between two passes.
    task_moves = or_(
        task_events.c.kind.in_(["returned", "checks_failed"]),
        and_(task_events.c.kind == "result", task_events.c.data["passed"].as_boolean()),
    )
    with transaction() as conn:
        t_count = dict(
            conn.execute(
                select(task_events.c.task_id, func.count())
                .where(task_moves)
                .group_by(task_events.c.task_id)
            ).all()
        )
        i_count = dict(
            conn.execute(
                select(issue_events.c.issue_id, func.count())
                .where(issue_events.c.kind.in_(["created", "ball", "status"]))
                .group_by(issue_events.c.issue_id)
            ).all()
        )
        current = [
            (
                "task",
                str(r.id),
                f"{r.ball_party or ''}#{t_count.get(r.id, 0)}"
                if r.state not in ("approved", "signed")
                else "",
                r.title,
                r.created_at,
            )
            for r in conn.execute(
                select(
                    tasks.c.id, tasks.c.ball_party, tasks.c.title, tasks.c.created_at, tasks.c.state
                )
            )
        ] + [
            (
                "issue",
                str(r.id),
                f"{r.ball_party or ''}#{i_count.get(r.id, 0)}" if r.status in OPEN_ISSUE else "",
                f"{r.title}\nМешает продолжать работу" if r.blocks_work else r.title,
                r.created_at,
            )
            for r in conn.execute(
                select(
                    issues.c.id,
                    issues.c.ball_party,
                    issues.c.title,
                    issues.c.created_at,
                    issues.c.status,
                    issues.c.blocks_work,
                )
            )
        ]
    seen = {"task": _marks("ball:task"), "issue": _marks("ball:issue")}
    for kind, ref, mark, title, created in current:
        before = seen[kind].get(ref)
        if before == mark:
            continue
        ball = mark.split("#", 1)[0]
        with transaction() as conn:
            _set_mark(conn, f"ball:{kind}", ref, mark)
            # The previous holder answered: the move left them.
            conn.execute(
                update(ball_moves)
                .where(
                    ball_moves.c.kind == kind,
                    ball_moves.c.ref == ref,
                    ball_moves.c.answered_at.is_(None),
                )
                .values(answered_at=_now())
            )
            if not ball or (before is None and created <= since):
                continue  # nobody's move, or an object that was there before notifications
            move_id = conn.execute(
                pg_insert(ball_moves)
                .values(kind=kind, ref=ref, party=ball)
                .returning(ball_moves.c.id)
            ).scalar_one()
        what = "Задание" if kind == "task" else f"Замечание № {ref}"
        link = f"/{'tasks' if kind == 'task' else 'issues'}/{ref}"
        holders = [p for p in everyone if ball in issue_store.principal_parties(p)]
        if holders or ball.startswith("ai:") or ball == "role:guest":
            # The ИИ-ГИП takes its own moves; the client's come with their cabinet (Cycle 3).
            _notify(
                _receivers(everyone, prefs, "ball", ball),
                _Event(
                    key=f"ball:{kind}:{ref}:{move_id}",
                    kind="ball",
                    title=f"{what}: ход за вами" if kind == "issue" else f"Ход за вами: «{title}»",
                    body=title if kind == "issue" else f"Задание № {ref}",
                    link=link,
                ),
            )
            continue
        # Nobody in the team answers for that party: the move would hang unseen.
        label = issue_store.party_label(ball)
        _notify(
            [
                person_key(p)
                for p in everyone
                if p.role == "gip" and _wants(prefs, person_key(p), "ball")
            ],
            _Event(
                key=f"ball:{kind}:{ref}:{move_id}",
                kind="ball",
                title=f"Ход у «{label}», но в команде за это никто не отвечает",
                body=f"{what}: {title}" if kind == "issue" else f"Задание № {ref}: {title}",
                link=link,
            ),
        )


def _signatures(cfg: Settings, everyone: list[Principal], prefs: dict[str, dict[str, Any]]) -> None:
    """A stage package went for signing: to the reviewer who signs it, or to whoever enters
    the signature for a party without access (the client's proxy, the ГИП)."""
    from karkas_ai.services import stage_package, task_store
    from karkas_ai.services.object_template import load_template

    ctx = task_store.TaskContext(
        wip_dir=cfg.wip_dir,
        master_context_dir=cfg.master_context_dir,
        base_geometry_dir=cfg.base_geometry_dir,
        deliverables_dir=cfg.deliverables_dir,
        template=load_template(cfg.object_template_path),
    )
    for person in everyone:
        key = person_key(person)
        if not _wants(prefs, key, "ball"):
            continue
        for item in stage_package.awaiting(ctx, person):
            title = (
                f"Пакет ждёт вашей подписи: итог стадии «{item.stage_name}»"
                if item.own
                else f"Внесите решение: {item.signer_label.lower()}, «{item.stage_name}»"
                if item.member_name
                else f"Решите за сторону: {item.signer_label.lower()}, «{item.stage_name}»"
            )
            _notify(
                [key],
                _Event(
                    key=f"sign:stage:{item.stage}:v{item.version}:{item.signer}",
                    kind="ball",
                    title=title,
                    body=f"Ворота {item.number}, пакет v{item.version} · "
                    + (item.member_name or "человека за стороной нет"),
                    link=item.link,
                ),
            )


def _overdue(everyone: list[Principal]) -> None:
    """Э3: an issue past its due date: once per due date to whoever holds its move."""
    today = datetime.now(UTC).date()
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(issues.c.id, issues.c.title, issues.c.ball_party, issues.c.due_date).where(
                    issues.c.status.in_(OPEN_ISSUE),
                    issues.c.due_date.is_not(None),
                    issues.c.due_date < today,
                )
            ).all()
        )
    for r in rows:
        holders = [
            person_key(p)
            for p in everyone
            if r.ball_party and r.ball_party in issue_store.principal_parties(p)
        ]
        # Nobody holds it (a party without a person): the lead hears of it.
        holders = holders or [person_key(p) for p in everyone if p.role == "gip"]
        _notify(
            holders,
            _Event(
                key=f"overdue:issue:{r.id}:{r.due_date.isoformat()}",
                kind="ball",
                title=f"Просрочено замечание {issue_store.issue_number(r.id)}",
                body=f"{r.title} · срок был {r.due_date.strftime('%d.%m.%Y')}",
                link=f"/issues/{r.id}",
            ),
        )


def _template(cfg: Settings, everyone: list[Principal]) -> None:
    """Plan К2: an edit of the object template the portal refused, once per edit, to the ГИП."""
    from karkas_ai.services.object_template import refusal

    found = refusal(cfg.object_template_path)
    if found is None:
        return
    still = (
        "Портал работает по прежней версии шаблона."
        if found.good_since
        else "Прежней исправной версии нет: страницы объекта не открываются."
    )
    _notify(
        [person_key(p) for p in everyone if p.role == "gip"],
        _Event(
            key=f"template:{found.path.name}:{found.changed_at.isoformat()}",
            kind="ball",
            title="Файл шаблона объекта не найден"
            if found.missing
            else "Правка шаблона объекта не принята",
            body=f"{found.reason} {still}",
            link="/overview",
        ),
    )


def _decisions(everyone: list[Principal], prefs: dict[str, dict[str, Any]]) -> None:
    """A decision on an issue goes to who raised it."""
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(issues.c.id, issues.c.title, issues.c.status, issues.c.author_name)
            ).all()
        )
    seen = _marks("issue_status")
    labels = {"resolved": "решено", "rejected": "отклонено", "closed": "закрыто"}
    for r in rows:
        ref = str(r.id)
        before = seen.get(ref)
        if before == r.status:
            continue
        with transaction() as conn:
            _set_mark(conn, "issue_status", ref, r.status)
        if before is None or r.status not in DECIDED_ISSUE:
            continue
        authors = [
            person_key(p)
            for p in everyone
            if p.name == r.author_name and _wants(prefs, person_key(p), "decisions")
        ]
        _notify(
            authors,
            _Event(
                key=f"decision:issue:{ref}:{r.status}",
                kind="decisions",
                title=f"Замечание № {ref}: {labels[r.status]}",
                body=r.title,
                link=f"/issues/{ref}",
            ),
        )


def _documents(cfg: Settings, everyone: list[Principal], prefs: dict[str, dict[str, Any]]) -> None:
    """A new version of a package goes to whoever works on its section."""
    from karkas_ai.services.deliverables_service import list_packages

    packages = list_packages(
        cfg.deliverables_dir, cfg.archive_dir, cfg.master_context_dir, cfg.status_base_url
    )
    seen = _marks("package")
    for pkg in packages:
        version = pkg.current_version or ""
        before = seen.get(pkg.pkg)
        if before == version:
            continue
        with transaction() as conn:
            _set_mark(conn, "package", pkg.pkg, version)
        if before is None or not version:
            continue
        section = PACKAGE_SECTIONS.get(pkg.pkg)
        persons = [
            person_key(p)
            for p in everyone
            if _wants(prefs, person_key(p), "documents")
            and (
                p.member_id is None
                or p.access == "lead"
                or (section is not None and f"domain:{section}" in p.acts_for)
            )
        ]
        _notify(
            persons,
            _Event(
                key=f"doc:{pkg.pkg}:{version}",
                kind="documents",
                title=f"Новая версия документов: «{pkg.title}» {version}",
                body=pkg.status_label,
                link=f"/documents/{pkg.pkg}",
            ),
        )


def _digest(everyone: list[Principal], prefs: dict[str, dict[str, Any]]) -> None:
    """The summary of the day, to who asked for it."""
    with transaction() as conn:
        row = conn.execute(
            select(ai_routine_runs.c.ref, ai_routine_runs.c.body)
            .where(ai_routine_runs.c.routine == "daily_summary", ai_routine_runs.c.body != "")
            .order_by(ai_routine_runs.c.id.desc())
            .limit(1)
        ).first()
    if row is None:
        return
    _notify(
        [person_key(p) for p in everyone if _wants(prefs, person_key(p), "digest")],
        _Event(
            key=f"digest:{row.ref}",
            kind="digest",
            title="Сводка дня от ИИ-ГИП",
            body=row.body,
            link="/ai",
        ),
    )


# --- Telegram ----------------------------------------------------------------------------


def telegram_ready(cfg: Settings) -> bool:
    return bool(cfg.telegram_bot_token and cfg.telegram_bot_name)


def link_telegram(cfg: Settings, principal: Principal) -> str:
    """A one-time link that binds the person's Telegram chat to the object's bot."""
    if not telegram_ready(cfg):
        raise ValueError("Telegram у объекта не подключён: нужен бот.")
    code = secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16]
    person = person_key(principal)
    _prefs_row(person)
    with transaction() as conn:
        conn.execute(
            update(notification_prefs)
            .where(notification_prefs.c.person == person)
            .values(link_code=code, link_code_at=_now())
        )
    return f"https://t.me/{cfg.telegram_bot_name}?start={code}"


def unlink_telegram(principal: Principal) -> None:
    with transaction() as conn:
        conn.execute(
            update(notification_prefs)
            .where(notification_prefs.c.person == person_key(principal))
            .values(telegram_chat=None, link_code=None, channel="portal")
        )


async def _telegram(cfg: Settings, client: httpx.AsyncClient) -> None:
    """Bind chats that sent their code, then send what has not gone out yet."""
    base = f"{cfg.telegram_api}/bot{cfg.telegram_bot_token}"
    offset = _marks("telegram").get("offset", "0")
    res = await client.get(f"{base}/getUpdates", params={"offset": offset, "timeout": 0})
    updates = res.json().get("result", []) if res.status_code == 200 else []
    for upd in updates:
        message = upd.get("message") or {}
        text = str(message.get("text") or "")
        chat = (message.get("chat") or {}).get("id")
        if text.startswith("/start ") and chat is not None:
            code = text.split(" ", 1)[1].strip()
            with transaction() as conn:
                bound = conn.execute(
                    update(notification_prefs)
                    .where(
                        notification_prefs.c.link_code == code,
                        notification_prefs.c.link_code_at > _now() - LINK_CODE_TTL,
                    )
                    .values(telegram_chat=str(chat), link_code=None, channel="telegram")
                    .returning(notification_prefs.c.person)
                ).first()
            await client.post(
                f"{base}/sendMessage",
                json={
                    "chat_id": chat,
                    "text": "Готово: уведомления объекта будут приходить сюда."
                    if bound
                    else "Ссылка устарела. Возьмите новую в портале: «Уведомления» → «Telegram».",
                },
            )
        with transaction() as conn:
            _set_mark(conn, "telegram", "offset", str(int(upd["update_id"]) + 1))

    with transaction() as conn:
        pending = list(
            conn.execute(
                select(notifications, notification_prefs.c.telegram_chat)
                .join(notification_prefs, notification_prefs.c.person == notifications.c.person)
                .where(
                    notifications.c.sent_at.is_(None),
                    notifications.c.send_error == "",
                    notification_prefs.c.channel == "telegram",
                    notification_prefs.c.telegram_chat.is_not(None),
                    notifications.c.created_at > _now() - timedelta(days=1),
                )
                .order_by(notifications.c.id)
                .limit(50)
            ).mappings()
        )
    for n in pending:
        link = f"{cfg.portal_url.rstrip('/')}{n['link']}" if n["link"] else ""
        text = "\n".join(x for x in (n["title"], n["body"], link) if x)
        try:
            sent = await client.post(
                f"{base}/sendMessage", json={"chat_id": n["telegram_chat"], "text": text[:4000]}
            )
            ok = sent.status_code == 200
            error = "" if ok else f"Telegram ответил {sent.status_code}"
        except httpx.HTTPError as exc:
            ok, error = False, f"Telegram недоступен ({type(exc).__name__})"
        with transaction() as conn:
            conn.execute(
                update(notifications)
                .where(notifications.c.id == n["id"])
                .values(sent_at=_now() if ok else None, send_error=error)
            )


# --- One pass ----------------------------------------------------------------------------


async def tick(cfg: Settings, client: httpx.AsyncClient | None = None) -> None:
    """Notice what changed, make the messages, send what goes to Telegram."""
    import asyncio

    def make() -> None:
        since = _since()
        everyone = people(cfg)
        prefs = _all_prefs()
        _balls(everyone, prefs, since)
        _decisions(everyone, prefs)
        _overdue(everyone)
        try:
            _template(cfg, everyone)
        except Exception:  # the passport unreadable (it picks the template): the rest still goes
            logger.exception("Object template check for notifications failed")
        try:
            _signatures(cfg, everyone, prefs)
        except Exception:  # the template or packages unreadable: the rest still goes
            logger.exception("Packages waiting for signature failed")
        try:
            _documents(cfg, everyone, prefs)
        except Exception:  # packages unreadable: the rest still goes
            logger.exception("Package versions for notifications failed")
        _digest(everyone, prefs)

    await asyncio.to_thread(make)
    if telegram_ready(cfg):
        own = client is None
        client = client or httpx.AsyncClient(timeout=TELEGRAM_TIMEOUT)
        try:
            await _telegram(cfg, client)
        except Exception:
            logger.warning("Telegram pass failed", exc_info=True)
        finally:
            if own:
                await client.aclose()


# --- The person's page -------------------------------------------------------------------


def view(cfg: Settings, principal: Principal) -> NotificationsView:
    person = person_key(principal)
    prefs = _prefs_row(person)
    parties = issue_store.principal_parties(principal)
    period = _now() - MEASURE_PERIOD
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(notifications)
                .where(notifications.c.person == person)
                .order_by(notifications.c.id.desc())
                .limit(50)
            ).mappings()
        )
        unread = conn.execute(
            select(func.count())
            .select_from(notifications)
            .where(notifications.c.person == person, notifications.c.read_at.is_(None))
        ).scalar_one()
        moves = conn.execute(
            select(ball_moves.c.at, ball_moves.c.answered_at).where(
                ball_moves.c.party.in_(parties), ball_moves.c.at > period
            )
        ).all()
    now = _now()
    # A move counts once it was answered, or once 24 hours passed without an answer.
    settled = [m for m in moves if m.answered_at is not None or now - m.at >= ANSWER_WINDOW]
    within = sum(
        1 for m in settled if m.answered_at is not None and m.answered_at - m.at <= ANSWER_WINDOW
    )
    return NotificationsView(
        items=[
            NotificationItem(
                id=r["id"],
                kind=r["kind"],
                title=r["title"],
                body=r["body"],
                link=r["link"],
                created_at=r["created_at"].isoformat(),
                read=r["read_at"] is not None,
                sent=r["sent_at"] is not None,
                send_error=r["send_error"],
            )
            for r in rows
        ],
        unread=unread,
        prefs=NotificationPrefs(
            channel=prefs["channel"],
            ball=True,
            decisions=prefs["decisions"],
            documents=prefs["documents"],
            digest=prefs["digest"],
        ),
        telegram=TelegramState(
            available=telegram_ready(cfg), linked=prefs["telegram_chat"] is not None
        ),
        answered_within_day=within,
        answered_total=len(settled),
    )


def mark_read(principal: Principal, notification_id: int | None = None) -> None:
    where = [notifications.c.person == person_key(principal), notifications.c.read_at.is_(None)]
    if notification_id is not None:
        where.append(notifications.c.id == notification_id)
    with transaction() as conn:
        conn.execute(update(notifications).where(and_(*where)).values(read_at=_now()))


def unread_count(principal: Principal) -> int:
    with transaction() as conn:
        return conn.execute(
            select(func.count())
            .select_from(notifications)
            .where(
                notifications.c.person == person_key(principal),
                notifications.c.read_at.is_(None),
            )
        ).scalar_one()
