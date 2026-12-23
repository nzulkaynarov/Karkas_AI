"""A stage's package for the outside parties and their signatures (plan package 3.3).

The portal assembles what the outside parties sign from the object template: the results
of the stage's assignments in their admitted versions, the document packages, the stage's
issues, and who did what. The one who leads the object sends it when every other gate
holds; the version is frozen then (files and their SHA-256, an inventory with a QR code).
Each party the template names signs that version, or returns it with notes (each return
becomes an issue). A document that changes after sending makes the version stale: a
signature on it no longer closes the gate. When every party has signed, code moves the
object to the next stage; nobody in the firm closes the gate by hand (docs/PROCESS.md).
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import Connection, RowMapping, insert, select, update

from karkas_ai.db import transaction
from karkas_ai.db.schema import (
    object_stage_events,
    signatures,
    stage_packages,
    task_events,
    task_results,
    tasks,
    team_members,
)
from karkas_ai.glossary import package_name
from karkas_ai.models import (
    StageAwaiting,
    StageGateView,
    StagePackageFile,
    StagePackagePart,
    StagePackageVersion,
    StageSigner,
)
from karkas_ai.services import (
    deliverables_service,
    issue_store,
    object_stage,
    object_template,
    task_store,
    team,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.deliverables_service import PACKAGE_TITLE_MAP
from karkas_ai.services.passport_service import passport_pdf, read_passport

PACKAGES_DIRNAME = "stage_packages"
OUTCOME_GATE = "outcome_signed"
STATUS_LABELS = {
    "sent": "На подписи",
    "signed": "Подписан",
    "returned": "Возвращён с замечаниями",
    "superseded": "Заменён новой версией",
}
SIGNER_LABELS = {
    "no_member": "Человека нет, решает ГИП",
    "no_package": "Ждёт пакет",
    "waiting": "Ждёт подписи",
    "signed": "Подписал",
    "returned": "Вернул с замечаниями",
}
#: A decision the ГИП took for a party without a person is never shown as its signature.
STAND_IN_LABELS = {"signed": "Принято за сторону", "returned": "Возвращено за сторону"}


class StagePackageError(ValueError):
    """The step is not possible now; the message says why, in plain words."""


class StagePackageForbiddenError(PermissionError):
    """The participant may not take this step."""


def _now() -> datetime:
    return datetime.now(UTC)


def _root(ctx: task_store.TaskContext) -> Path:
    return ctx.wip_dir.parent


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file(ctx: task_store.TaskContext, path: Path, url: str, name: str = "") -> dict[str, Any]:
    return {
        "name": name or path.name,
        "path": path.relative_to(_root(ctx)).as_posix(),
        "size": path.stat().st_size,
        "sha256": _sha256(path),
        "url": url,
    }


# ---------- what goes into the package ----------


def _passport_part(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    if "passport_filled" not in ctx.template.stage_gates(stage):
        return []
    path = ctx.master_context_dir / "project_passport.md"
    return [
        {
            "key": "passport",
            "kind": "documents",
            "label": "Паспорт объекта",
            "ready": path.is_file(),
            "detail": "название, адрес, нормы, бюджет",
            "link": "/source?tab=passport",
            # Hashed as the source (staleness), frozen as the sheet people read.
            "files": [
                _file(ctx, path, "/api/passport/document", "Паспорт объекта.pdf")
                | {"render": "passport_pdf"}
            ]
            if path.is_file()
            else [],
        }
    ]


def _admitted_result(conn: Connection, task_id: int) -> RowMapping | None:
    """The latest admitted result version of an assignment."""
    return (
        conn.execute(
            select(task_results)
            .where(task_results.c.task_id == task_id, task_results.c.status == "approved")
            .order_by(task_results.c.version.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )


def _result_fields(ctx: task_store.TaskContext, task_id: int, result: RowMapping) -> dict[str, Any]:
    """What a package part carries of an admitted result: who, and its files with hashes."""
    version = result["version"]
    folder = ctx.files_root / str(task_id) / f"v{version}"
    return {
        "ready": True,
        "version": version,
        "made_by": result["made_by"],
        "entered_by": result["entered_by_name"],
        "approved_by": result["approved_by"],
        "files": [
            _file(
                ctx,
                folder / f["name"],
                f"/api/tasks/{task_id}/results/{version}/files/{f['name']}",
            )
            for f in result["files"]
            if (folder / f["name"]).is_file()
        ],
    }


def _task_parts(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    summaries = [
        t
        for t in task_store.list_tasks(ctx, None, stage=stage)
        if t.assignee.key != task_store.AI_PARTY and t.signed_by != object_template.INTERNAL
    ]
    issued = {t.template_key for t in summaries if t.template_key}
    out: list[dict[str, Any]] = []
    with transaction() as conn:
        # An admitted result never changes: new room views are a new assignment, and the
        # package carries the latest one only, as «Модель» → «Виды» shows it.
        views = conn.execute(
            select(tasks.c.id).where(
                tasks.c.id.in_([t.id for t in summaries]), tasks.c.checks.contains(["room_views"])
            )
        ).scalars()
        replaced = set(sorted(views)[:-1])
        absent = task_store.absent_sections(conn)
        for t in summaries:
            if t.id in replaced:
                continue
            part: dict[str, Any] = {
                "key": f"task:{t.id}",
                "kind": "task",
                "label": t.title,
                "task_id": t.id,
                "link": f"/tasks/{t.id}",
                "files": [],
            }
            result = _admitted_result(conn, t.id) if t.state in task_store.DONE_STATES else None
            if result is None:
                part |= {"ready": False, "detail": f"{t.state_label} · {t.assignee.label}"}
            else:
                part |= _result_fields(ctx, t.id, result) | {
                    "detail": f"v{result['version']} · "
                    + (
                        f"внёс и допустил {result['approved_by']}: в разделе нет человека"
                        if (t.id, result["version"]) in absent
                        else f"сделал {result['made_by']} · допустил {result['approved_by']}"
                    ),
                }
            out.append(part)
    for tt in ctx.template.tasks:
        if tt.stage == stage and tt.key not in issued and tt.signed_by != object_template.INTERNAL:
            out.append(
                {
                    "key": f"template:{tt.key}",
                    "kind": "task",
                    "label": tt.title,
                    "ready": False,
                    "detail": "Задание не выдано",
                    "link": f"/tasks?tab=stage:{stage}",
                    "files": [],
                }
            )
    return out


def _report_part(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    """The ИИ-ГИП's draft of the stage report: in the package only once a person admitted
    it, and marked as the ИИ-ГИП's draft (plan package 3.8). Never required."""
    from karkas_ai.services.ai_desk import AI_KEY_PREFIX, STAGE_REPORT

    reports = [
        t
        for t in task_store.list_tasks(ctx, None, stage=stage)
        # given again, an earlier report keeps the key with its own number after «#»
        if (t.template_key or "").split("#")[0] == f"{AI_KEY_PREFIX}{STAGE_REPORT}"
        and t.state in task_store.DONE_STATES
    ]
    if not reports:
        return []
    t = reports[-1]
    with transaction() as conn:
        result = _admitted_result(conn, t.id)
    if result is None:
        return []
    return [
        {
            "key": f"report:{t.id}",
            "kind": "task",
            "label": "Отчёт об увязке разделов",
            "task_id": t.id,
            "link": f"/tasks/{t.id}",
            "ai_draft": True,
            "detail": (
                f"что с чем сверено и что решено · v{result['version']}"
                f" · допустил {result['approved_by']}"
            ),
        }
        | _result_fields(ctx, t.id, result)
    ]


def _document_parts(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    if "packages_fresh" not in ctx.template.stage_gates(stage):
        return []
    failing = {
        link.to.rsplit("/", 1)[-1]
        for link in object_stage.check_one(ctx, stage, "packages_fresh").links
    }
    out = []
    for pkg in PACKAGE_TITLE_MAP:
        folder = ctx.deliverables_dir / pkg
        files = sorted(p for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []
        data: dict[str, Any] = {}
        meta = folder / "package_meta.json"
        if meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        version = str(data.get("current_version") or "")
        # Decision Р14: a document goes for signing once the one who leads the object
        # admitted its current version.
        admitted = bool(version) and data.get("admitted_version") == version
        files = [p for p in files if p.name != "package_meta.json"]
        ready = pkg not in failing and bool(files) and admitted
        if pkg in failing or not files:
            state = "устарел или собран не полностью"
        elif not admitted:
            state = "ждёт допуска"
        else:
            state = f"допустил {data.get('admitted_by', '')}"
        out.append(
            {
                "key": f"documents:{pkg}",
                "kind": "documents",
                "label": package_name(pkg),
                "ready": ready,
                "detail": (f"{version} · " if version else "") + state,
                "link": f"/documents/{pkg}",
                "pkg": pkg,
                "version": version,
                "files": [_file(ctx, p, f"/api/packages/{pkg}/files/{p.name}") for p in files],
            }
        )
    return out


def _issue_part(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    if "no_open_issues" not in ctx.template.stage_gates(stage):
        return []
    active = issue_store.list_issues(ctx.wip_dir, status="active")
    open_ids = {i.id for i in active}
    closed = [i for i in issue_store.list_issues(ctx.wip_dir) if i.id not in open_ids]
    return [
        {
            "key": "issues",
            "kind": "issues",
            "label": "Замечания стадии",
            "ready": not active,
            "detail": f"{len(closed)} закрыто · {len(active)} открыто",
            "link": "/issues",
            "files": [],
            "issues": [
                {"number": i.number, "title": i.title, "status": i.status} for i in closed + active
            ],
        }
    ]


def assemble(ctx: task_store.TaskContext, stage: str) -> list[dict[str, Any]]:
    """The package as it would go now, with the hashes of its files."""
    return [
        *_passport_part(ctx, stage),
        *_task_parts(ctx, stage),
        *_report_part(ctx, stage),
        *_document_parts(ctx, stage),
        *_issue_part(ctx, stage),
    ]


def _part_view(part: dict[str, Any]) -> StagePackagePart:
    return StagePackagePart(
        key=part["key"],
        label=part["label"],
        detail=part.get("detail", ""),
        ready=part["ready"],
        kind=part["kind"],
        link=part.get("link"),
        ai_draft=bool(part.get("ai_draft")),
        files=[
            StagePackageFile(
                name=f["name"], size=f["size"], sha256=f["sha256"], url=f.get("url") or None
            )
            for f in part["files"]
        ],
    )


# ---------- the sent versions ----------


def _latest(conn: Connection, stage: str) -> RowMapping | None:
    return (
        conn.execute(
            select(stage_packages)
            .where(stage_packages.c.stage == stage)
            .order_by(stage_packages.c.version.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )


def _stale_reasons(
    ctx: task_store.TaskContext, conn: Connection, manifest: dict[str, Any]
) -> list[str]:
    """What changed since the version was sent: a document, or a newer result."""
    reasons: list[str] = []
    for part in manifest.get("parts", []):
        changed = False
        for f in part.get("files", []):
            path = _root(ctx) / f["path"]
            if not path.is_file() or _sha256(path) != f["sha256"]:
                changed = True
                break
        if part.get("task_id") and not changed:
            row = conn.execute(select(tasks.c.state).where(tasks.c.id == part["task_id"])).scalar()
            newer = conn.execute(
                select(task_results.c.version)
                .where(task_results.c.task_id == part["task_id"])
                .order_by(task_results.c.version.desc())
                .limit(1)
            ).scalar()
            changed = row not in task_store.DONE_STATES or newer != part.get("version")
        if changed:
            reasons.append(f"«{part['label']}» изменился после отправки")
    return reasons


def _package_dir(ctx: task_store.TaskContext, stage: str, version: int) -> Path:
    return ctx.wip_dir / PACKAGES_DIRNAME / stage / f"v{version}"


def _version_view(
    ctx: task_store.TaskContext, conn: Connection, row: RowMapping
) -> StagePackageVersion:
    stale = _stale_reasons(ctx, conn, row["manifest"]) if row["status"] == "sent" else []
    return StagePackageVersion(
        version=row["version"],
        status=row["status"],
        status_label="Устарел" if stale else STATUS_LABELS[row["status"]],
        sent_by=row["sent_by_name"],
        sent_at=row["created_at"].isoformat(),
        stale=bool(stale),
        stale_reasons=stale,
        inventory_url=f"/api/object/gates/{row['stage']}/packages/{row['version']}/inventory",
        parts=[_part_view(p) for p in row["manifest"].get("parts", [])],
    )


def _signatures_on(conn: Connection, stage: str, version: int) -> dict[str, RowMapping]:
    out: dict[str, RowMapping] = {}
    for r in conn.execute(
        select(signatures)
        .where(signatures.c.subject == f"stage:{stage}", signatures.c.version == version)
        .order_by(signatures.c.id)
    ).mappings():
        out[r["signer"]] = r
    return out


def _signer_keys(ctx: task_store.TaskContext, stage: str) -> list[str]:
    info = ctx.template.stage_info.get(stage)
    return list(info.signed_by) if info else []


def awaiting(ctx: task_store.TaskContext, principal: Principal) -> list[StageAwaiting]:
    """Stage packages on signing that wait for this person: their own signature (a
    reviewer), or one they enter for a party without access (the client, decision Р15)."""
    out: list[StageAwaiting] = []
    labels = dict(ctx.template.signers)
    keys = ctx.template.stage_keys()
    with transaction() as conn:
        sent = list(
            conn.execute(select(stage_packages).where(stage_packages.c.status == "sent")).mappings()
        )
        for row in sent:
            stage = ctx.template.resolve_stage(row["stage"])
            if stage not in keys or _stale_reasons(ctx, conn, row["manifest"]):
                continue
            signed = _signatures_on(conn, row["stage"], row["version"])
            for key in _signer_keys(ctx, stage):
                if key in signed:
                    continue
                member = team.signer_member(key)
                if member is None:
                    own, enters = False, principal.role == "gip"
                else:
                    own, enters = team.sign_rights(member, principal)
                if not (own or enters):
                    continue
                out.append(
                    StageAwaiting(
                        stage=stage,
                        stage_name=ctx.template.stage_name(stage),
                        number=ctx.template.stage_number(stage),
                        version=row["version"],
                        signer=key,
                        signer_label=labels.get(key, key),
                        member_name=member["name"] if member else None,
                        own=own,
                        sent_at=row["created_at"].isoformat(),
                        link=f"/gates/{stage}",
                    )
                )
    return out


def outcome_status(ctx: task_store.TaskContext, stage: str) -> tuple[bool, str]:
    """Whether the stage result is signed from outside, and in words what it waits for."""
    keys = _signer_keys(ctx, stage)
    if not keys:
        return True, "Подпись снаружи не нужна"
    labels = dict(ctx.template.signers)
    with transaction() as conn:
        latest = _latest(conn, stage)
        if latest is None:
            return False, "Пакет ещё не отправлен на подпись"
        if latest["status"] == "returned":
            return False, f"Пакет v{latest['version']} вернули с замечаниями"
        if latest["status"] == "sent" and _stale_reasons(ctx, conn, latest["manifest"]):
            return False, f"Пакет v{latest['version']} устарел: отправьте новую версию"
        signed = _signatures_on(conn, stage, latest["version"])
    waiting = [
        labels.get(k, k) for k in keys if k not in signed or signed[k]["decision"] != "signed"
    ]
    if waiting:
        return False, f"Пакет v{latest['version']} ждёт подписи: {', '.join(waiting).lower()}"
    return True, f"Подписан пакет v{latest['version']}"


# ---------- the gate page ----------


def _proxy_name(conn: Connection, member: RowMapping) -> str | None:
    if not member["proxy_id"]:
        return None
    return conn.execute(
        select(team_members.c.name).where(team_members.c.id == member["proxy_id"])
    ).scalar()


def _signers(
    ctx: task_store.TaskContext,
    conn: Connection,
    stage: str,
    latest: RowMapping | None,
    stale: bool,
    principal: Principal | None,
    active: bool,
) -> list[StageSigner]:
    labels = dict(ctx.template.signers)
    signed = _signatures_on(conn, stage, latest["version"]) if latest else {}
    out = []
    for key in _signer_keys(ctx, stage):
        member = team.signer_member(key)
        sig = signed.get(key)
        state: Literal["no_member", "no_package", "waiting", "signed", "returned"]
        if latest is None or stale or latest["status"] == "superseded":
            state = "no_package" if member else "no_member"
        elif sig is not None:
            state = "returned" if sig["decision"] == "returned" else "signed"
        elif latest["status"] == "returned":
            state = "no_package" if member else "no_member"
        else:
            state = "waiting" if member else "no_member"
        how = ""
        can_sign = can_enter = False
        waits = sig is None and latest is not None and not stale and latest["status"] == "sent"
        can_stand_in = (
            member is None
            and waits
            and active
            and principal is not None
            and principal.role == "gip"
        )
        if member is not None:
            if member["access"] in team.PROXIED:
                proxy = _proxy_name(conn, member)
                how = f"не работает в портале, вносит {proxy or 'тот, кто ведёт объект'}"
            else:
                how = "подписывает в портале"
            if state == "waiting" and active and principal is not None:
                can_sign, can_enter = team.sign_rights(member, principal)
        out.append(
            StageSigner(
                key=key,
                label=labels.get(key, key),
                member_name=member["name"] if member else None,
                how=how,
                state=state,
                state_label=(
                    STAND_IN_LABELS[state]
                    if sig is not None
                    and sig["received_via"] == task_store.STAND_IN
                    and state in STAND_IN_LABELS
                    else SIGNER_LABELS[state]
                ),
                can_sign=can_sign,
                can_enter=can_enter,
                can_stand_in=can_stand_in,
                signature=task_store._signature(sig, ctx.template) if sig else None,
            )
        )
    return out


def view(ctx: task_store.TaskContext, principal: Principal | None, stage: str) -> StageGateView:
    stage = ctx.template.resolve_stage(stage)
    keys = ctx.template.stage_keys()
    if stage not in keys:
        raise StagePackageError("Такой стадии нет в шаблоне объекта.")
    overview = object_stage.state(ctx, principal)
    now = keys.index(overview.current)
    idx = keys.index(stage)
    position: Literal["done", "current", "next"] = (
        "done" if idx < now else "current" if idx == now else "next"
    )
    active = position == "current" and idx + 1 < len(keys)
    gates = object_stage.check_gates(ctx, stage) if position != "done" else []
    with transaction() as conn:
        latest = _latest(conn, stage)
        package = _version_view(ctx, conn, latest) if latest else None
        signers = _signers(
            ctx, conn, stage, latest, bool(package and package.stale), principal, active
        )
        opened = conn.execute(
            select(object_stage_events.c.created_at, object_stage_events.c.stage).order_by(
                object_stage_events.c.id.desc()
            )
        ).all()
    opened_at = next(
        (r.created_at.isoformat() for r in opened if ctx.template.resolve_stage(r.stage) == stage),
        None,
    )
    others_ok = all(g.state == "ok" for g in gates if g.key != OUTCOME_GATE)
    pending = package is not None and package.status in {"sent", "signed"} and not package.stale
    return StageGateView(
        stage=stage,
        stage_name=ctx.template.stage_name(stage),
        number=idx,
        outcome=ctx.template.stage_info[stage].outcome if stage in ctx.template.stage_info else "",
        state=position,
        next_name=ctx.template.stage_name(keys[idx + 1]) if idx + 1 < len(keys) else None,
        opened_at=opened_at,
        stages=overview.stages,
        gates=gates,
        parts=[_part_view(p) for p in assemble(ctx, stage)] if active else [],
        package=package,
        signers=signers,
        can_send=active and others_ok and not pending,
        can_change=principal is not None and principal.role == "gip",
    )


# ---------- sending the package ----------


def _qr_data_uri(payload: str) -> str:
    import qrcode

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=5, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer)  # PNG by default
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _inventory_pdf(
    ctx: task_store.TaskContext,
    stage: str,
    version: int,
    manifest: dict[str, Any],
    link: str,
    by: str,
) -> bytes:
    from weasyprint import HTML

    e = html.escape
    passport = read_passport(ctx.master_context_dir)
    rows = []
    for part in manifest["parts"]:
        files = "<br>".join(
            f"{e(f['name'])} <span class='h'>{f['sha256'][:16]}</span>" for f in part["files"]
        )
        rows.append(
            f"<tr><td>{e(part['label'])}</td><td>{e(part.get('detail', ''))}</td>"
            f"<td>{files}</td></tr>"
        )
        for issue in part.get("issues", []):
            rows.append(
                f"<tr><td></td><td>{e(issue['number'])} {e(issue['title'])}</td>"
                f"<td>{e(issue['status'])}</td></tr>"
            )
    signers = ", ".join(manifest["signers"]) or "—"
    page = f"""<html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 16mm }}
body {{ font-family: sans-serif; font-size: 9.5pt; color: #111 }}
h1 {{ font-size: 15pt; margin: 0 0 4mm }} table {{ width: 100%; border-collapse: collapse }}
td, th {{ border-bottom: 0.5pt solid #bbb; padding: 2mm 1.5mm; vertical-align: top }}
th {{ text-align: left }}
.h {{ font-family: monospace; color: #555 }} .qr {{ float: right; width: 30mm }}
</style></head><body>
<img class="qr" src="{_qr_data_uri(link)}">
<h1>Опись пакета: итог стадии «{e(manifest["stage_name"])}», версия {version}</h1>
<p>{e(passport.object_name or "")}<br>Отправил: {e(by)}, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC<br>
Подписывают: {e(signers)}<br>Проверка состава: {e(link)}</p>
<table><tr><th>Часть</th><th>Что это</th><th>Файлы и их отпечатки SHA-256</th></tr>
{"".join(rows)}</table></body></html>"""
    return bytes(HTML(string=page).write_pdf())


def send(
    ctx: task_store.TaskContext, principal: Principal, stage: str, portal_url: str
) -> StageGateView:
    """Freeze the stage package as a new version and hand it to the outside parties."""
    if principal.role != "gip":
        raise StagePackageForbiddenError("Пакет на подпись отправляет тот, кто ведёт объект.")
    stage = ctx.template.resolve_stage(stage)
    keys = ctx.template.stage_keys()
    if stage != object_stage.current(ctx) or keys.index(stage) + 1 >= len(keys):
        raise StagePackageError("Отправить можно пакет текущей стадии.")
    failing = [
        g.title
        for g in object_stage.check_gates(ctx, stage)
        if g.key != OUTCOME_GATE and g.state != "ok"
    ]
    if failing:
        raise StagePackageError("Не выполнено: " + "; ".join(failing) + ".")
    parts = assemble(ctx, stage)
    missing = [p["label"] for p in parts if not p["ready"]]
    if missing:
        raise StagePackageError("В пакете не готово: " + ", ".join(missing) + ".")
    labels = dict(ctx.template.signers)
    with transaction() as conn:
        latest = _latest(conn, stage)
        if latest is not None and latest["status"] == "signed":
            raise StagePackageError("Итог стадии уже подписан.")
        if (
            latest is not None
            and latest["status"] == "sent"
            and not _stale_reasons(ctx, conn, latest["manifest"])
        ):
            raise StagePackageError(f"Пакет v{latest['version']} уже на подписи.")
        version = (latest["version"] if latest else 0) + 1
        if latest is not None and latest["status"] == "sent":
            conn.execute(
                update(stage_packages)
                .where(stage_packages.c.id == latest["id"])
                .values(status="superseded", closed_at=_now())
            )
        link = f"{portal_url.rstrip('/')}/gates/{stage}?v={version}"
        manifest: dict[str, Any] = {
            "stage_name": ctx.template.stage_name(stage),
            "signers": [labels.get(k, k) for k in _signer_keys(ctx, stage)],
            "parts": parts,
            "link": link,
        }
        folder = _package_dir(ctx, stage, version)
        folder.mkdir(parents=True, exist_ok=True)
        _freeze(ctx, stage, version, folder, parts)
        inventory = folder / "opis.pdf"
        inventory.write_bytes(_inventory_pdf(ctx, stage, version, manifest, link, principal.name))
        manifest["inventory"] = {
            "path": inventory.relative_to(_root(ctx)).as_posix(),
            "sha256": _sha256(inventory),
        }
        conn.execute(
            insert(stage_packages).values(
                stage=stage,
                version=version,
                manifest=manifest,
                sent_by_name=principal.name,
                sent_by_role=principal.role,
            )
        )
    return view(ctx, principal, stage)


def _freeze(
    ctx: task_store.TaskContext,
    stage: str,
    version: int,
    folder: Path,
    parts: list[dict[str, Any]],
) -> None:
    """Keep a copy of every file of the version as it is sent (plan К7).

    Drafts are rebuilt and archived, results superseded: the copy is what the outside party
    signed, readable years later. The manifest keeps the source path too, for staleness.
    """
    frozen = folder / "files"
    for pi, part in enumerate(parts):
        for fi, f in enumerate(part["files"]):
            target = frozen / f"{pi:02d}-{fi:02d}-{task_store.safe_name(f['name'])}"
            target.parent.mkdir(parents=True, exist_ok=True)
            source = _root(ctx) / f["path"]
            if f.get("render") == "passport_pdf":
                if _sha256(source) != f["sha256"]:
                    raise StagePackageError(
                        f"«{f['name']}» изменился во время отправки: повторите."
                    )
                target.write_bytes(passport_pdf(ctx.master_context_dir))
            else:
                shutil.copy2(source, target)
                if _sha256(target) != f["sha256"]:
                    raise StagePackageError(
                        f"«{f['name']}» изменился во время отправки: повторите."
                    )
            f["frozen"] = target.relative_to(_root(ctx)).as_posix()
            f["frozen_sha256"] = _sha256(target)
            f["url"] = f"/api/object/gates/{stage}/packages/{version}/files/{pi}/{fi}"


def frozen_file(
    ctx: task_store.TaskContext, stage: str, version: int, part: int, index: int
) -> tuple[Path, str]:
    """A file of a sent version as it was sent, and its name."""
    stage = ctx.template.resolve_stage(stage)
    with transaction() as conn:
        row = conn.execute(
            select(stage_packages.c.manifest).where(
                stage_packages.c.stage == stage, stage_packages.c.version == version
            )
        ).scalar()
    try:
        f = (row or {})["parts"][part]["files"][index]
    except (KeyError, IndexError, TypeError):
        raise task_store.TaskNotFoundError(version) from None
    path = _root(ctx) / f.get("frozen", "")
    if "frozen" not in f or not path.is_file():
        # Sent before copies were kept: only the hash is on record.
        raise task_store.TaskNotFoundError(version)
    if _sha256(path) != f.get("frozen_sha256"):
        raise StagePackageError(
            "Копия файла не совпадает с отправленной: откройте резервную копию."
        )
    return path, f["name"]


def inventory_file(ctx: task_store.TaskContext, stage: str, version: int) -> Path:
    path = _package_dir(ctx, ctx.template.resolve_stage(stage), version) / "opis.pdf"
    if not path.is_file():
        raise task_store.TaskNotFoundError(version)
    return path


# ---------- the outside signature ----------


def sign(
    ctx: task_store.TaskContext,
    principal: Principal,
    stage: str,
    *,
    status_base_url: str = "",
    signer: str,
    decision: str,
    note: str = "",
    via: str = "",
    on: date | None = None,
    proof: list[tuple[str, bytes]] | None = None,
    norm: str = "",
    place: str = "",
    due: date | None = None,
) -> StageGateView:
    """An outside party signs the stage package, or returns it with notes."""
    if decision not in {"signed", "returned"}:
        raise StagePackageError("Решение: подписать или вернуть с замечаниями.")
    if decision == "returned" and not note.strip():
        raise StagePackageError("Напишите замечания: что исправить.")
    proof = proof or []
    if sum(len(d) for _, d in proof) > task_store.MAX_PROOF_BYTES:
        raise StagePackageError("Подтверждение больше 50 МБ.")
    stage = ctx.template.resolve_stage(stage)
    if stage != object_stage.current(ctx):
        raise StagePackageError("Подписывают итог текущей стадии.")
    if signer not in _signer_keys(ctx, stage):
        raise StagePackageError("Эта сторона не подписывает итог стадии.")
    label = dict(ctx.template.signers).get(signer, signer)
    member = team.signer_member(signer)
    # Nobody in the team signs as this party: the ГИП decides for it, and the record says so.
    stand_in = member is None
    own, enters = (False, False) if member is None else team.sign_rights(member, principal)
    if member is None:
        if principal.role != "gip":
            raise StagePackageForbiddenError(f"За сторону «{label}» человека нет: решает ГИП.")
    elif not own and not enters:
        raise StagePackageForbiddenError(f"Подписывает {label.lower()}: {member['name']}.")
    if enters and not own:
        if via not in task_store.RECEIVED_VIA:
            raise StagePackageError("Укажите, как получено решение.")
        if on is None:
            raise StagePackageError("Укажите, когда получено решение.")
        if not proof:
            raise StagePackageError(
                "Приложите подтверждение: фото подписанного листа, скан или сообщение."
            )
    entering = enters and not own
    names = [task_store.safe_name(n) for n, _ in proof]
    signed_docs: list[tuple[str, str, list[str]]] = []
    with transaction() as conn:
        latest = _latest(conn, stage)
        if latest is None or latest["status"] != "sent":
            raise StagePackageError("Подписывать нечего: пакет не отправлен на подпись.")
        if _stale_reasons(ctx, conn, latest["manifest"]):
            raise StagePackageError("Пакет устарел: подпись к новой версии не относится.")
        version = latest["version"]
        if signer in _signatures_on(conn, stage, version):
            raise StagePackageError("Решение по этой версии уже записано.")
        sig_id = conn.execute(
            insert(signatures)
            .values(
                subject=f"stage:{stage}",
                version=version,
                signer=signer,
                member_id=member["id"] if member else None,
                signer_name=member["name"] if member else task_store.stand_in_name(principal),
                decision=decision,
                note=note.strip(),
                entered_by_name=principal.name,
                entered_by_role=task_store._who(principal),
                received_via=task_store.STAND_IN if stand_in else via if entering else "",
                received_on=on if entering else None,
                proof=[{"name": n, "size": len(d)} for n, (_, d) in zip(names, proof, strict=True)],
            )
            .returning(signatures.c.id)
        ).scalar_one()
        if proof:
            folder = task_store.signatures_root(ctx) / str(sig_id)
            folder.mkdir(parents=True, exist_ok=False)
            for n, (_, data) in zip(names, proof, strict=True):
                (folder / n).write_bytes(data)
        if decision == "returned":
            conn.execute(
                update(stage_packages)
                .where(stage_packages.c.id == latest["id"])
                .values(status="returned", closed_at=_now())
            )
        else:
            signed = _signatures_on(conn, stage, version)
            if all(
                signed.get(k) is not None and signed[k]["decision"] == "signed"
                for k in _signer_keys(ctx, stage)
            ):
                signed_docs = _close(ctx, conn, stage, latest, signed)
    for pkg, pkg_version, who in signed_docs:
        # The documents of the package are signed with the stage: only now are they stamped
        # «Утверждено» (decision Р14); a failure here leaves them drafts, nothing else.
        deliverables_service.record_package_signature(
            deliverables_dir=ctx.deliverables_dir,
            archive_dir=ctx.deliverables_dir.parent / "99_ARCHIVE",
            master_context_dir=ctx.master_context_dir,
            status_base_url=status_base_url,
            pkg=pkg,
            version=pkg_version,
            signers=who,
            note=f"Итог стадии «{ctx.template.stage_name(stage)}», пакет v{version}",
        )
    if decision == "returned":
        number = ctx.template.stage_number(stage)
        issue_store.create_issue(
            ctx.wip_dir,
            principal,
            title=f"Ворота {number}: замечания — {label.lower()}",
            description=(
                note.strip()
                + "".join(
                    f"\n{k}: {v}"
                    for k, v in (
                        ("Норма", norm.strip()),
                        ("Место", place.strip()),
                        ("Срок устранения", due.strftime("%d.%m.%Y") if due else ""),
                    )
                    if v
                )
                + f"\n\nПакет итога стадии «{ctx.template.stage_name(stage)}», "
                f"версия {version}. Вернул: {member['name'] if member else principal.name}"
                + (f", внёс {principal.name}." if entering else ".")
            ),
            due_date=due,
        )
    return view(ctx, principal, stage)


def _close(
    ctx: task_store.TaskContext,
    conn: Connection,
    stage: str,
    latest: RowMapping,
    signed: dict[str, RowMapping],
) -> list[tuple[str, str, list[str]]]:
    """Every party signed: the package is signed, the stage's work with it, and code moves
    the object to the next stage. Returns the document packages to stamp as signed: none
    when the ГИП decided for a party without a person. The stage goes on, but «Утверждено»
    comes only from an outside signature (decision Р14), so the sheets stay drafts."""
    conn.execute(
        update(stage_packages)
        .where(stage_packages.c.id == latest["id"])
        .values(status="signed", closed_at=_now())
    )
    # Work signed with the stage result is signed now, by the same parties.
    labels = dict(ctx.template.signers)
    who = [f"{labels.get(k, k)}: {s['signer_name']}" for k, s in signed.items()]
    stood_in = any(s["received_via"] == task_store.STAND_IN for s in signed.values())
    docs = [
        (part["pkg"], part["version"], who)
        for part in latest["manifest"].get("parts", [])
        if part.get("pkg") and part.get("version") and not stood_in
    ]
    for part in latest["manifest"].get("parts", []):
        task_id = part.get("task_id")
        if not task_id:
            continue
        row = conn.execute(select(tasks).where(tasks.c.id == task_id)).mappings().first()
        if row is None or row["signed_by"] != object_template.SIGNED_WITH_STAGE:
            continue
        if row["state"] != "approved":
            continue
        for sig in signed.values():
            conn.execute(
                insert(signatures).values(
                    subject=f"task:{task_id}",
                    version=part["version"],
                    signer=sig["signer"],
                    member_id=sig["member_id"],
                    signer_name=sig["signer_name"],
                    decision="signed",
                    note=f"В составе итога стадии, пакет v{latest['version']}",
                    entered_by_name=sig["entered_by_name"],
                    entered_by_role=sig["entered_by_role"],
                    received_via=sig["received_via"],
                    received_on=sig["received_on"],
                    proof=[],
                )
            )
        conn.execute(
            update(tasks).where(tasks.c.id == task_id).values(state="signed", updated_at=_now())
        )
        conn.execute(
            insert(task_events).values(
                task_id=task_id,
                kind="signed",
                author_name=", ".join(s["signer_name"] for s in signed.values()),
                author_role="outside",
                data={
                    "version": part["version"],
                    "stage": True,
                    "package": latest["version"],
                    **({"stand_in": True} if stood_in else {}),
                },
            )
        )
    keys = ctx.template.stage_keys()
    nxt = keys[keys.index(stage) + 1] if keys.index(stage) + 1 < len(keys) else None
    if nxt is None:
        return docs
    conn.execute(
        insert(object_stage_events).values(
            stage=nxt,
            from_stage=stage,
            by_name="; ".join(f"{labels.get(k, k)}: {s['signer_name']}" for k, s in signed.items()),
            by_role="signature",
            note=(
                f"Итог стадии принят, пакет v{latest['version']}: за сторону без человека решил ГИП"
                if stood_in
                else f"Итог стадии подписан снаружи, пакет v{latest['version']}"
            ),
            gates=[],
        )
    )
    return docs
