"""Team as data (plan package 2.7).

Five access levels are fixed in code (leads the object, leads a section, executor, reviewer,
client), plus «no access» for a participant someone else enters for. Everything else is
data of the object: who the participant is (any specialist or company), what they work as,
in which sections. Sections come from the object template; the lead engineer may add more.

A participant signs in by a personal link: single use, 7 days. Opening it starts a session
on that device (HttpOnly cookie). Only SHA-256 hashes of links and sessions are stored.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, RowMapping, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from karkas_ai.db import transaction
from karkas_ai.db.schema import member_tokens, object_sections, tasks, team_members
from karkas_ai.models import (
    InviteInfo,
    TeamLevel,
    TeamMember,
    TeamMemberRequest,
    TeamSection,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.object_template import ObjectTemplate, load_template

# key -> (people's name, portal role it gives, what it opens)
LEVELS: dict[str, tuple[str, str | None, str]] = {
    "lead": ("Ведёт объект", "gip", "Всё по объекту: стадии, задания, утверждение"),
    "section": ("Ведёт раздел", "foreman", "Задания и замечания своих разделов, рабочее место"),
    "reviewer": ("Проверяет", "foreman", "Видит работу и проверяет её, рабочее место"),
    "executor": ("Исполнитель", "foreman", "Свои задания и исходные к ним"),
    "client": ("Заказчик", "guest", "Показ проекта; пока подписи заказчика вносит уполномоченный"),
    "none": ("Без доступа", None, "В портал не входит: за него вносит уполномоченный"),
}
# Levels that sign in by a link now. The client's own cabinet comes with plan package 4.1.
INVITABLE = {"lead", "section", "reviewer", "executor"}
# Who may sign for an outside party: never a member of the firm (the reference process).
SIGNER_ACCESS = {"reviewer", "client", "none"}
# Levels someone else enters for (a proxy): no access, and the client until the cabinet.
PROXIED = {"none", "client"}
INVITE_DAYS = 7
SESSION_DAYS = 30
SEEN_EVERY = timedelta(minutes=5)
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{20,200}$")


class TeamError(ValueError):
    """A request about the team that cannot be done; the message says why."""


class TeamNotFoundError(LookupError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def levels() -> list[TeamLevel]:
    return [TeamLevel(key=k, label=label, hint=hint) for k, (label, _, hint) in LEVELS.items()]  # type: ignore[arg-type]


def level_label(access: str) -> str:
    return LEVELS[access][0]


# ---------- sections ----------


def ensure_sections(template: ObjectTemplate) -> None:
    """Put the template's sections into the object (once; names already there stay)."""
    if not template.sections:
        return
    with transaction() as conn:
        conn.execute(
            pg_insert(object_sections)
            .values([{"key": k, "name": n, "origin": "template"} for k, n in template.sections])
            .on_conflict_do_nothing(index_elements=["key"])
        )


_template_path: Path | None = None


def use_template(path: Path) -> None:
    """The object template whose sections seed an object that has none yet."""
    global _template_path
    _template_path = path


def section_names() -> dict[str, str]:
    def read() -> dict[str, str]:
        with transaction() as conn:
            rows = conn.execute(
                select(object_sections.c.key, object_sections.c.name).order_by(
                    object_sections.c.created_at, object_sections.c.key
                )
            )
            return {r.key: r.name for r in rows}

    names = read()
    if not names and _template_path is not None and _template_path.is_file():
        ensure_sections(load_template(_template_path))
        names = read()
    return names


def sections(template: ObjectTemplate) -> list[TeamSection]:
    ensure_sections(template)
    with transaction() as conn:
        rows = list(
            conn.execute(select(object_sections).order_by(object_sections.c.created_at)).mappings()
        )
        members = list(
            conn.execute(
                select(team_members.c.sections).where(team_members.c.active.is_(True))
            ).scalars()
        )
    order = {k: i for i, (k, _) in enumerate(template.sections)}
    rows.sort(key=lambda r: (order.get(r["key"], len(order)), r["created_at"]))
    return [
        TeamSection(
            key=r["key"],
            name=r["name"],
            origin=r["origin"],
            members=sum(1 for s in members if r["key"] in (s or [])),
        )
        for r in rows
    ]


def add_section(template: ObjectTemplate, name: str) -> TeamSection:
    name = " ".join(name.split())
    if not name:
        raise TeamError("Назовите раздел.")
    ensure_sections(template)
    with transaction() as conn:
        taken = {n.casefold() for n in conn.execute(select(object_sections.c.name)).scalars()}
        if name.casefold() in taken:
            raise TeamError(f"Раздел «{name}» уже есть в объекте.")
        key = f"own-{secrets.token_hex(4)}"
        conn.execute(insert(object_sections).values(key=key, name=name, origin="added"))
    return TeamSection(key=key, name=name, origin="added")


# ---------- members ----------


def member_label(member_id: int) -> str | None:
    with transaction() as conn:
        return conn.execute(
            select(team_members.c.name).where(team_members.c.id == member_id)
        ).scalar()


def member_access(party: str) -> str | None:
    """Access level of an active member party (`member:<id>`), else None."""
    kind, _, value = party.partition(":")
    if kind != "member" or not value.isdigit():
        return None
    with transaction() as conn:
        return conn.execute(
            select(team_members.c.access).where(
                team_members.c.id == int(value), team_members.c.active.is_(True)
            )
        ).scalar()


def signer_member(signer: str) -> RowMapping | None:
    """The active participant who signs for this outside party (first added wins)."""
    with transaction() as conn:
        return (
            conn.execute(
                select(team_members)
                .where(
                    team_members.c.signs_as == signer,
                    team_members.c.active.is_(True),
                    team_members.c.access.in_(SIGNER_ACCESS),
                )
                .order_by(team_members.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )


def sign_rights(member: RowMapping, principal: Principal) -> tuple[bool, bool]:
    """(signs themselves, enters for them): a reviewer signs under their own sign-in; for a
    party that does not work in the portal (the client, a state body) the signature is
    entered with proof by their proxy or the one who leads the object (decision Р15)."""
    own = principal.member_id == member["id"] and member["access"] == "reviewer"
    enters = member["access"] in PROXIED and (
        principal.role == "gip" or f"member:{member['id']}" in principal.enters_for
    )
    return own, enters


def member_parties() -> list[tuple[str, str]]:
    """Active members as parties a move can go to."""
    with transaction() as conn:
        rows = conn.execute(
            select(team_members.c.id, team_members.c.name)
            .where(team_members.c.active.is_(True))
            .order_by(team_members.c.id)
        )
        return [(f"member:{r.id}", r.name) for r in rows]


def _validate(
    conn: Connection,
    payload: TeamMemberRequest,
    member_id: int | None,
    template: ObjectTemplate | None = None,
) -> None:
    known = set(conn.execute(select(object_sections.c.key)).scalars())
    unknown = [s for s in payload.sections if s not in known]
    if unknown:
        raise TeamError("Такого раздела нет в объекте.")
    if payload.signs_as:
        if template is not None and payload.signs_as not in dict(template.signers):
            raise TeamError("Такой подписывающей стороны нет в шаблоне объекта.")
        if payload.access not in SIGNER_ACCESS:
            raise TeamError(
                "Подписывает сторона вне фирмы: заказчик, проверяющий или участник без доступа."
            )
    if payload.access == "none" and payload.proxy_id is None:
        raise TeamError("Укажите, кто вносит за участника без доступа.")
    if payload.access in PROXIED and payload.proxy_id is not None:
        proxy = conn.execute(
            select(team_members.c.access, team_members.c.active).where(
                team_members.c.id == payload.proxy_id
            )
        ).first()
        if proxy is None or not proxy.active or proxy.access in {"none", "client"}:
            raise TeamError("Вносить за участника может только участник команды с доступом.")
        if payload.proxy_id == member_id:
            raise TeamError("Участник не может вносить сам за себя.")


def _values(payload: TeamMemberRequest) -> dict[str, Any]:
    return {
        "kind": payload.kind,
        "name": payload.name.strip(),
        "contact_name": payload.contact_name.strip(),
        "contact": payload.contact.strip(),
        "works_as": payload.works_as.strip(),
        "sections": list(dict.fromkeys(payload.sections)),
        "access": payload.access,
        "proxy_id": payload.proxy_id if payload.access in PROXIED else None,
        "signs_as": payload.signs_as if payload.access in SIGNER_ACCESS else "",
        "confirm_inputs": payload.confirm_inputs,
        "active": payload.active,
    }


def create_member(
    template: ObjectTemplate, payload: TeamMemberRequest, principal: Principal
) -> int:
    ensure_sections(template)
    with transaction() as conn:
        _validate(conn, payload, None, template)
        return int(
            conn.execute(
                insert(team_members)
                .values(**_values(payload), created_by=principal.name)
                .returning(team_members.c.id)
            ).scalar_one()
        )


def update_member(template: ObjectTemplate, member_id: int, payload: TeamMemberRequest) -> None:
    ensure_sections(template)
    with transaction() as conn:
        if (
            conn.execute(select(team_members.c.id).where(team_members.c.id == member_id)).first()
            is None
        ):
            raise TeamNotFoundError(member_id)
        _validate(conn, payload, member_id, template)
        conn.execute(
            update(team_members)
            .where(team_members.c.id == member_id)
            .values(**_values(payload), updated_at=func.now())
        )
        # No sign-in left for someone without access or taken off the object.
        if payload.access not in INVITABLE or not payload.active:
            _revoke(conn, member_id)


def _revoke(conn: Connection, member_id: int) -> None:
    conn.execute(
        update(member_tokens)
        .where(member_tokens.c.member_id == member_id, member_tokens.c.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )


def revoke(member_id: int) -> None:
    with transaction() as conn:
        _revoke(conn, member_id)


def list_members(template: ObjectTemplate) -> list[TeamMember]:
    names = {s.key: s.name for s in sections(template)}
    now = _now()
    with transaction() as conn:
        rows = list(conn.execute(select(team_members).order_by(team_members.c.id)).mappings())
        live = conn.execute(
            select(
                member_tokens.c.member_id, member_tokens.c.kind, member_tokens.c.expires_at
            ).where(
                member_tokens.c.revoked_at.is_(None),
                member_tokens.c.expires_at > now,
                (member_tokens.c.kind == "session") | member_tokens.c.used_at.is_(None),
            )
        ).all()
        open_tasks = dict(
            conn.execute(
                select(tasks.c.assignee, func.count())
                .where(tasks.c.state.not_in(["approved", "signed"]))
                .group_by(tasks.c.assignee)
            ).all()
        )
        first_open = dict(
            conn.execute(
                select(tasks.c.assignee, func.min(tasks.c.id))
                .where(tasks.c.state.not_in(["approved", "signed"]))
                .group_by(tasks.c.assignee)
            ).all()
        )
    by_id = {r["id"]: r["name"] for r in rows}
    sessions = {t.member_id for t in live if t.kind == "session"}
    invites: dict[int, datetime] = {}
    for t in live:
        if t.kind == "invite":
            invites[t.member_id] = max(invites.get(t.member_id, t.expires_at), t.expires_at)
    return [
        TeamMember(
            id=r["id"],
            party=f"member:{r['id']}",
            kind=r["kind"],
            name=r["name"],
            contact_name=r["contact_name"],
            contact=r["contact"],
            works_as=r["works_as"],
            sections=list(r["sections"] or []),
            section_names=[names.get(s, s) for s in r["sections"] or []],
            access=r["access"],
            access_label=level_label(r["access"]),
            proxy_id=r["proxy_id"],
            proxy_name=by_id.get(r["proxy_id"]) if r["proxy_id"] else None,
            signs_as=r["signs_as"],
            signs_as_label=dict(template.signers).get(r["signs_as"], "") if r["signs_as"] else "",
            confirm_inputs=r["confirm_inputs"],
            active=r["active"],
            signed_in=r["id"] in sessions,
            invite_until=invites[r["id"]].isoformat() if r["id"] in invites else None,
            last_seen_at=r["last_seen_at"].isoformat() if r["last_seen_at"] else None,
            open_tasks=int(open_tasks.get(f"member:{r['id']}", 0)),
            open_task_id=first_open.get(f"member:{r['id']}"),
        )
        for r in rows
    ]


# ---------- sign-in by a personal link ----------


def invite(member_id: int, principal: Principal) -> tuple[str, datetime]:
    """A new personal link; earlier unused links of this member stop working."""
    with transaction() as conn:
        row = (
            conn.execute(select(team_members).where(team_members.c.id == member_id))
            .mappings()
            .first()
        )
        if row is None:
            raise TeamNotFoundError(member_id)
        if not row["active"]:
            raise TeamError("Участник убран из объекта: сначала верните его.")
        if row["access"] not in INVITABLE:
            raise TeamError(
                "Кабинета заказчика пока нет: его ответы и подписи вносит уполномоченный"
                " за участника."
                if row["access"] == "client"
                else "У участника нет доступа: за него вносит уполномоченный."
            )
        conn.execute(
            update(member_tokens)
            .where(
                member_tokens.c.member_id == member_id,
                member_tokens.c.kind == "invite",
                member_tokens.c.used_at.is_(None),
                member_tokens.c.revoked_at.is_(None),
            )
            .values(revoked_at=func.now())
        )
        token = secrets.token_urlsafe(32)
        expires = _now() + timedelta(days=INVITE_DAYS)
        conn.execute(
            insert(member_tokens).values(
                member_id=member_id,
                kind="invite",
                token_hash=_hash(token),
                expires_at=expires,
                created_by=principal.name,
            )
        )
    return token, expires


def _live_invite(conn: Connection, token: str) -> RowMapping:
    if not _TOKEN.match(token):
        raise TeamError("Ссылка неверная.")
    row = (
        conn.execute(
            select(
                member_tokens,
                team_members.c.name,
                team_members.c.works_as,
                team_members.c.access,
                team_members.c.active,
                team_members.c.kind.label("member_kind"),
                team_members.c.contact_name,
            )
            .join(team_members, team_members.c.id == member_tokens.c.member_id)
            .where(member_tokens.c.token_hash == _hash(token), member_tokens.c.kind == "invite")
        )
        .mappings()
        .first()
    )
    if row is None:
        raise TeamError("Ссылка неверная. Попросите новую у того, кто ведёт объект.")
    if row["used_at"] is not None:
        raise TeamError("По этой ссылке уже вошли. Попросите новую у того, кто ведёт объект.")
    if row["revoked_at"] is not None or not row["active"] or row["access"] not in INVITABLE:
        raise TeamError("Ссылка больше не действует. Попросите новую у того, кто ведёт объект.")
    if row["expires_at"] <= _now():
        raise TeamError("Срок ссылки истёк. Попросите новую у того, кто ведёт объект.")
    return row


def invite_info(token: str, object_name: str) -> InviteInfo:
    with transaction() as conn:
        row = _live_invite(conn, token)
    shown = (
        row["contact_name"]
        if row["member_kind"] == "company" and row["contact_name"]
        else row["name"]
    )
    return InviteInfo(
        object_name=object_name,
        invited_by=row["created_by"],
        name=shown,
        works_as=row["works_as"] or level_label(row["access"]).lower(),
        access_label=level_label(row["access"]),
        expires_at=row["expires_at"].isoformat(),
    )


def join(token: str, name: str) -> str:
    """Use the link once: a session token for this device."""
    name = " ".join(name.split())
    if not name:
        raise TeamError("Напишите, как к вам обращаться.")
    with transaction() as conn:
        row = _live_invite(conn, token)
        conn.execute(
            update(member_tokens).where(member_tokens.c.id == row["id"]).values(used_at=func.now())
        )
        # A person names themselves; a company's contact is who signed in.
        field = "contact_name" if row["member_kind"] == "company" else "name"
        conn.execute(
            update(team_members)
            .where(team_members.c.id == row["member_id"])
            .values({field: name, "last_seen_at": func.now()})
        )
        session = secrets.token_urlsafe(32)
        conn.execute(
            insert(member_tokens).values(
                member_id=row["member_id"],
                kind="session",
                token_hash=_hash(session),
                expires_at=_now() + timedelta(days=SESSION_DAYS),
                created_by=row["created_by"],
            )
        )
    return session


def _principal(row: RowMapping, enters_for: tuple[str, ...] = ()) -> Principal:
    access = row["access"]
    role = LEVELS[access][1] or "guest"
    shown = (
        f"{row['contact_name']}, {row['name']}"
        if row["kind"] == "company" and row["contact_name"]
        else row["name"]
    )
    acts_for = tuple(f"domain:{s}" for s in row["sections"] or [])
    if access == "lead":
        acts_for += ("role:gip",)
    return Principal(
        name=shown,
        role=role,  # type: ignore[arg-type]
        member_id=row["id"],
        acts_for=acts_for,
        level_label=level_label(access),
        enters_for=enters_for,
        access=access,
    )


def may_edit_model(principal: Principal | None, model_sections: frozenset[str]) -> bool:
    """Who works in the model editor: the lead engineer, and the lead of a section the
    object template lets arrange furniture, light and finishes (plan package 2.9)."""
    if principal is None:
        return False
    if principal.role == "gip":
        return True
    return principal.access == "section" and any(
        f"domain:{key}" in principal.acts_for for key in model_sections
    )


def principal_for_session(token: str | None) -> Principal | None:
    if not token or not _TOKEN.match(token):
        return None
    now = _now()
    with transaction() as conn:
        row = (
            conn.execute(
                select(team_members, member_tokens.c.id.label("token_id"))
                .join(member_tokens, member_tokens.c.member_id == team_members.c.id)
                .where(
                    member_tokens.c.token_hash == _hash(token),
                    member_tokens.c.kind == "session",
                    member_tokens.c.revoked_at.is_(None),
                    member_tokens.c.expires_at > now,
                    team_members.c.active.is_(True),
                )
            )
            .mappings()
            .first()
        )
        if row is None or row["access"] not in INVITABLE:
            return None
        proxied = tuple(
            f"member:{i}"
            for i in conn.execute(
                select(team_members.c.id).where(
                    team_members.c.proxy_id == row["id"],
                    team_members.c.access.in_(PROXIED),
                    team_members.c.active.is_(True),
                )
            ).scalars()
        )
        if row["last_seen_at"] is None or now - row["last_seen_at"] > SEEN_EVERY:
            conn.execute(
                update(team_members).where(team_members.c.id == row["id"]).values(last_seen_at=now)
            )
    return _principal(row, proxied)


def end_session(token: str | None) -> None:
    if not token or not _TOKEN.match(token):
        return
    with transaction() as conn:
        conn.execute(
            update(member_tokens)
            .where(member_tokens.c.token_hash == _hash(token), member_tokens.c.kind == "session")
            .values(revoked_at=func.now())
        )


def active_principals() -> list[Principal]:
    """Every member who works in the portal, as they act (sections, those they enter for)."""
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(team_members).where(
                    team_members.c.active.is_(True), team_members.c.access.in_(INVITABLE)
                )
            ).mappings()
        )
        proxies = conn.execute(
            select(team_members.c.id, team_members.c.proxy_id).where(
                team_members.c.access == "none",
                team_members.c.active.is_(True),
                team_members.c.proxy_id.is_not(None),
            )
        ).all()
    entered: dict[int, list[str]] = {}
    for member_id, proxy_id in proxies:
        entered.setdefault(proxy_id, []).append(f"member:{member_id}")
    return [_principal(r, tuple(entered.get(r["id"], []))) for r in rows]
