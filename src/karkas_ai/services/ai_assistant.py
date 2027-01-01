"""ИИ-ГИП chat: deterministic Diff proposals first, then a model answer via the host gateway."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from karkas_ai.config import Settings
from karkas_ai.glossary import domain_name
from karkas_ai.models import (
    AiApplyResponse,
    AiChatRequest,
    AiChatResponse,
    AiKeptEdit,
    AiProposal,
    AiProposalDiff,
    AiStatusResponse,
    DomainCode,
    IssueLocation,
)
from karkas_ai.services import ai_worker, attached, issue_store, llm_trace, section_draft
from karkas_ai.services.auth import Principal
from karkas_ai.services.eh_table_service import (
    list_eh_openings,
    refresh_eh_derived_artifacts,
    resolve_opening_record_id,
)
from karkas_ai.services.job_queue import JobQueueManager
from karkas_ai.services.llm_gateway import LlmGateway, LlmUnavailable, install
from karkas_ai.services.rfc_service import create_rfc

logger = logging.getLogger(__name__)

_TALK_S = 3 * 3600  # a talk keeps what was attached this long after its last question
_TALKS = 40  # talks kept at once; the one silent longest gives way
_NO_TALK = "karkas-desk"  # what a page sends that names no talk of its own
# where an answer goes when it is not a page, and what the ИИ-ГИП is told of that place
_CHANNELS = {
    "telegram": (
        "Ответ уйдёт человеку в Telegram, его читают с телефона на объекте: пиши коротко, "
        "простым текстом, без таблиц и разметки, числа с единицами. Карточки правки там нет: "
        "если правка сохранена, скажи её номер и что решение — в портале."
    ),
}


def rooms_brief(repo_root: Path) -> str:
    """Rooms of the EH house with names and areas, from the plan section (names from IfcSpace)."""
    path = repo_root / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation" / "eh_section_1200.json"
    try:
        rooms = json.loads(path.read_text(encoding="utf-8")).get("rooms", [])
    except (OSError, ValueError):
        return ""
    return "; ".join(
        f"пом. {r['num']} {r.get('name') or ''} {r.get('area_m2')} м²".replace("  ", " ")
        for r in rooms
    )


class AiAssistantService:
    """Stateful proposal store and deterministic + LLM chat coordinator."""

    def __init__(self, cfg: Settings, job_queue: JobQueueManager) -> None:
        self._cfg = cfg
        self._jobs = job_queue
        self._lock = threading.Lock()
        self._proposals: dict[str, AiProposal] = {}
        # what was attached in a talk, by who talks and the talk's id: (when, the files)
        self._talks: dict[tuple[str, str], tuple[float, attached.Attached]] = {}
        self.llm = LlmGateway(cfg, gpu_gate=job_queue.gpu_gate)
        install(self.llm)

    def get_status(self) -> AiStatusResponse:
        classes = self.llm.model_classes()
        return AiStatusResponse(
            provider="gateway" if self.llm.gateway_ready else "local_only",
            model=classes.get("work", classes.get("reference", "")),
            litellm_base_url=self._cfg.litellm_base_url,
            ollama_base_url=self._cfg.ollama_base_url,
            langfuse_enabled=llm_trace.enabled(self._cfg),
            concurrency_limit=self._jobs.concurrency_limit,
            gateway_ready=self.llm.gateway_ready,
            model_classes=classes,
            https_port=self._cfg.https_port or None,
            in_flight=self.llm.in_flight,
            waiting=self.llm.waiting,
        )

    def _store_proposal(self, proposal: AiProposal) -> AiProposal:
        with self._lock:
            self._proposals[proposal.proposal_id] = proposal
        return proposal

    def _get_proposal(self, proposal_id: str) -> AiProposal | None:
        with self._lock:
            return self._proposals.get(proposal_id)

    def _load_electrical_summary(self) -> dict[str, Any]:
        summary_path = self._cfg.wip_dir / "D02_Electrical_Automation" / "electrical_summary.json"
        if not summary_path.is_file():
            return {}
        try:
            return dict(json.loads(summary_path.read_text(encoding="utf-8")))
        except ValueError:
            return {}

    def _load_mep_summary(self) -> dict[str, Any]:
        summary_path = self._cfg.wip_dir / "D03_MEP_HVAC_Plumbing" / "mep_summary.json"
        if not summary_path.is_file():
            return {}
        try:
            return dict(json.loads(summary_path.read_text(encoding="utf-8")))
        except ValueError:
            return {}

    def _load_fabrication_summary(self) -> dict[str, Any]:
        summary_path = self._cfg.wip_dir / "D04_Custom_Fabrication" / "fabrication_summary.json"
        if not summary_path.is_file():
            return {}
        try:
            return dict(json.loads(summary_path.read_text(encoding="utf-8")))
        except ValueError:
            return {}

    def _load_budget_summary(self) -> dict[str, Any]:
        summary_path = self._cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
        if not summary_path.is_file():
            return {}
        try:
            return dict(json.loads(summary_path.read_text(encoding="utf-8")))
        except ValueError:
            return {}

    def _detect_proposals(self, message: str) -> list[AiProposal]:
        proposals: list[AiProposal] = []
        text = message.strip()
        lower = text.lower()

        # Pattern 1: Update EH opening (e.g., "Окно О8 кухни 1360x1420 низ 860")
        op_match = re.search(
            r"(?:\b|[^а-яa-z0-9])([ОODД]\s?[1-9]|Window_0[1-9]|Door_0[1-7])(?:\b|[^0-9])",
            text,
            flags=re.IGNORECASE,
        )
        if op_match and any(
            kw in lower
            for kw in ("мм", "окн", "двер", "высот", "ширин", "низ", "подокон", "×", "x")
        ):
            raw_mark = re.sub(r"\s+", "", op_match.group(1)).upper()
            rec_id = resolve_opening_record_id(self._cfg.repo_root, raw_mark)
            if rec_id:
                current_items = {i.record_id: i for i in list_eh_openings(self._cfg.repo_root)}
                cur = current_items[rec_id]
                w_val: float | None = None
                h_val: float | None = None
                s_val: float | None = None

                pair_match = re.search(r"(\d{3,4})\s*[xх×*]\s*(\d{3,4})", lower)
                if pair_match:
                    w_val = float(pair_match.group(1))
                    h_val = float(pair_match.group(2))
                mw = re.search(r"ширин\w*\s*[:=]?\s*(\d{3,4})", lower)
                if mw:
                    w_val = float(mw.group(1))
                mh = re.search(r"высот\w*\s*[:=]?\s*(\d{3,4})", lower)
                if mh:
                    h_val = float(mh.group(1))
                ms = re.search(r"(?:низ|подокон\w*)\s*[:=]?\s*(\d{1,4})", lower)
                if ms:
                    s_val = float(ms.group(1))

                diffs: list[AiProposalDiff] = []
                payload: dict[str, Any] = {
                    "record_id": rec_id,
                    "element_name": cur.element_name,
                    "mark": cur.mark,
                    "status": "замер",
                    "source": "ИИ-ГИП / Karkas Desk v0.2",
                    "note": "Уточнено в разговоре с ИИ-ГИП (сверить перед заказом изделий)",
                }
                if w_val is not None:
                    payload["width_mm"] = w_val
                    diffs.append(
                        AiProposalDiff(
                            field="ширина, мм",
                            target=cur.mark,
                            before=f"{cur.width_mm:.0f}",
                            after=f"{w_val:.0f}",
                        )
                    )
                if h_val is not None:
                    payload["height_mm"] = h_val
                    diffs.append(
                        AiProposalDiff(
                            field="высота, мм",
                            target=cur.mark,
                            before=f"{cur.height_mm:.0f}",
                            after=f"{h_val:.0f}",
                        )
                    )
                if s_val is not None:
                    payload["sill_mm"] = s_val
                    diffs.append(
                        AiProposalDiff(
                            field="низ / подоконник, мм",
                            target=cur.mark,
                            before=f"{cur.sill_mm:.0f}",
                            after=f"{s_val:.0f}",
                        )
                    )

                if diffs:
                    affected: list[DomainCode] = ["D01_Architecture_Layout"]
                    if cur.mark in {"О8", "О9", "О7"} or 8 in cur.room_nums:
                        affected.extend(["D02_Electrical_Automation", "D04_Custom_Fabrication"])
                    if 6 in cur.room_nums:
                        affected.append("D03_MEP_HVAC_Plumbing")
                    prop = AiProposal(
                        proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                        action_type="update_opening",
                        title=f"Замечание: изменить проём {cur.mark}",
                        summary_ru=(
                            "ИИ-ГИП сам размер не меняет: создаст замечание с предложением "
                            "«было → станет». Решение примет ГИП; после него пересоберутся "
                            "модель дома, план, виды и пакеты."
                        ),
                        affected_domains=list(dict.fromkeys(affected)),
                        red_zone=(6 in cur.room_nums),
                        diffs=diffs,
                        payload=payload,
                    )
                    proposals.append(self._store_proposal(prop))

        # Pattern 2: Update electrical circuit power or phase (e.g., "линия 2.03 мощность 3800 Вт")
        cid_match = re.search(r"\b([123]\.(?:0[1-9]|1\d))\b", text)
        if cid_match and any(kw in lower for kw in ("лини", "мощност", "вт", "квт", "фаз")):
            cid = cid_match.group(1)
            summary = self._load_electrical_summary()
            circuits = {c["cid"]: c for c in summary.get("circuits", [])}
            cur_c = circuits.get(cid)
            if cur_c:
                new_power: int | None = None
                new_phase: str | None = None
                kw_m = re.search(r"(\d+(?:[.,]\d+)?)\s*квт", lower)
                w_m = re.search(r"(\d{2,5})\s*вт", lower)
                if kw_m:
                    new_power = int(round(float(kw_m.group(1).replace(",", ".")) * 1000))
                elif w_m:
                    new_power = int(w_m.group(1))
                ph_m = re.search(r"\b(L[123])\b", text, flags=re.IGNORECASE)
                if ph_m:
                    new_phase = ph_m.group(1).upper()

                diffs = []
                override: dict[str, Any] = {"cid": cid}
                if new_power is not None and new_power != int(cur_c["power_w"]):
                    override["power_w"] = new_power
                    diffs.append(
                        AiProposalDiff(
                            field="мощность, Вт",
                            target=f"Линия {cid}",
                            before=str(cur_c["power_w"]),
                            after=str(new_power),
                        )
                    )
                if new_phase is not None and new_phase != cur_c["phase"]:
                    override["phase"] = new_phase
                    diffs.append(
                        AiProposalDiff(
                            field="фаза",
                            target=f"Линия {cid}",
                            before=str(cur_c["phase"]),
                            after=new_phase,
                        )
                    )
                if diffs:
                    prop = AiProposal(
                        proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                        action_type="update_circuit",
                        title=f"Изменить линию {cid} ({cur_c['name']})",
                        summary_ru=(
                            "Линия сохраняется, пересчитываются баланс фаз и ведомость материалов, "
                            "выпускается новый черновик пакета «Электрика»."
                        ),
                        affected_domains=["D02_Electrical_Automation"],
                        red_zone=bool(cur_c.get("red_zone", False)),
                        diffs=diffs,
                        payload=override,
                    )
                    proposals.append(self._store_proposal(prop))

        # Pattern 2b: Update MEP boiler / BKN parameters (e.g., "БКН 200 л" or "котёл 24 кВт")
        if not proposals and any(kw in lower for kw in ("бкн", "котёл", "котел", "бойлер")):
            mep = self._load_mep_summary()
            cur_boiler = float(mep.get("boiler_kw", 28.0))
            cur_bkn = int(mep.get("bkn_liters", 150))
            mep_payload: dict[str, Any] = {}
            mep_diffs: list[AiProposalDiff] = []

            bkn_m = re.search(r"(\d{2,3})\s*л(?:\b|ит)", lower)
            if bkn_m and any(k in lower for k in ("бкн", "бойлер")):
                new_bkn = int(bkn_m.group(1))
                if new_bkn != cur_bkn:
                    mep_payload["bkn_liters"] = new_bkn
                    mep_diffs.append(
                        AiProposalDiff(
                            field="объём БКН, л",
                            target="Котельная пом. 6",
                            before=str(cur_bkn),
                            after=str(new_bkn),
                        )
                    )
            blr_m = re.search(r"(\d{2,3})\s*квт", lower)
            if blr_m and any(k in lower for k in ("котёл", "котел")):
                new_kw = float(blr_m.group(1))
                if new_kw != cur_boiler:
                    mep_payload["boiler_kw"] = new_kw
                    mep_diffs.append(
                        AiProposalDiff(
                            field="мощность котла, кВт",
                            target="Котельная пом. 6",
                            before=f"{cur_boiler:g}",
                            after=f"{new_kw:g}",
                        )
                    )
            if mep_diffs:
                prop = AiProposal(
                    proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                    action_type="update_mep",
                    title="Обновить оборудование котельной пом. 6",
                    summary_ru=(
                        "Параметры сохраняются, пересчитываются баланс тепла и ведомость "
                        "материалов, выпускается новый черновик пакета «Отопление и вода»."
                    ),
                    affected_domains=[
                        "D03_MEP_HVAC_Plumbing",
                        "D02_Electrical_Automation",
                    ],
                    red_zone=True,
                    diffs=mep_diffs,
                    payload=mep_payload,
                )
                proposals.append(self._store_proposal(prop))

        # Pattern 2c: Update PKG_03 fabrication parameters (kitchen length / countertop height)
        if not proposals and any(kw in lower for kw in ("кухн", "гарнитур", "столешниц")):
            fab = self._load_fabrication_summary()
            cur_len = int(fab.get("kitchen_length_mm", 3600))
            cur_top = int(fab.get("countertop_height_mm", 900))
            fab_payload: dict[str, Any] = {}
            fab_diffs: list[AiProposalDiff] = []

            len_m = re.search(r"(?:длин\w*|гарнитур\w*)[^0-9]{0,12}(\d{4})", lower)
            if len_m:
                new_len = max(2400, min(4800, int(len_m.group(1))))
                if new_len != cur_len:
                    fab_payload["kitchen_length_mm"] = new_len
                    fab_diffs.append(
                        AiProposalDiff(
                            field="длина гарнитура, мм",
                            target="Кухня КХ-1 (пом. 8)",
                            before=str(cur_len),
                            after=str(new_len),
                        )
                    )
            top_m = re.search(r"(?:столешниц\w*|высот\w*)[^0-9]{0,12}(\d{3})", lower)
            if top_m and "столешниц" in lower:
                new_top = max(820, min(950, int(top_m.group(1))))
                if new_top != cur_top:
                    fab_payload["countertop_height_mm"] = new_top
                    fab_diffs.append(
                        AiProposalDiff(
                            field="высота столешницы, мм",
                            target="Кухня КХ-1 (пом. 8)",
                            before=str(cur_top),
                            after=str(new_top),
                        )
                    )
            if fab_diffs:
                prop = AiProposal(
                    proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                    action_type="update_fabrication",
                    title="Обновить параметры кухни КХ-1",
                    summary_ru=(
                        "Параметры сохраняются, пересчитываются модули и ведомость материалов, "
                        "заново выпускаются файлы для цеха и черновик пакета «Изделия и мебель»."
                    ),
                    affected_domains=[
                        "D04_Custom_Fabrication",
                        "D02_Electrical_Automation",
                        "D03_MEP_HVAC_Plumbing",
                    ],
                    red_zone=False,
                    diffs=fab_diffs,
                    payload=fab_payload,
                )
                proposals.append(self._store_proposal(prop))

        # Pattern 3: Create RFC
        if not proposals and any(
            kw in lower
            for kw in ("замечани", "rfc", "запрос на правк", "согласовать", "проверить высоту")
        ):
            affected_rfc: list[DomainCode] = ["D01_Architecture_Layout"]
            if any(k in lower for k in ("электр", "розет", "щит", "лини", "узо", "фартук")):
                affected_rfc.append("D02_Electrical_Automation")
            if any(k in lower for k in ("котл", "котель", "газ", "сакз", "радиатор", "труб")):
                affected_rfc.append("D03_MEP_HVAC_Plumbing")
            if any(k in lower for k in ("кухн", "мебел", "шкаф", "фартук")):
                affected_rfc.append("D04_Custom_Fabrication")
            clean_title = re.sub(
                r"^(создай\s+(?:rfc|замечание)\s*[:\-–]?\s*)", "", text, flags=re.IGNORECASE
            )
            clean_title = (clean_title[:78] + "…") if len(clean_title) > 80 else clean_title
            red = any(k in lower for k in ("газ", "сакз", "котл", "заземл", "10ма", "бассейн"))
            prop = AiProposal(
                proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                action_type="create_rfc",
                title=f"Создать замечание: {clean_title}",
                summary_ru=("Появится замечание, его увидят все затронутые разделы."),
                affected_domains=list(dict.fromkeys(affected_rfc)),
                red_zone=red,
                diffs=[
                    AiProposalDiff(
                        field="новое замечание",
                        target=", ".join(domain_name(d) for d in affected_rfc),
                        before="—",
                        after=clean_title,
                    )
                ],
                payload={
                    "title": clean_title,
                    "description": text,
                    "origin_domain": affected_rfc[0],
                    "affected_domains": affected_rfc,
                    "red_zone": red,
                    "author": "ИИ-ГИП (чат)",
                },
            )
            proposals.append(self._store_proposal(prop))

        # Pattern 4: Rebuild packages / drawings
        if not proposals and any(
            kw in lower for kw in ("пересобер", "обнови чертеж", "выпусти пакет", "пересчитай")
        ):
            target = "packages_only" if "электр" in lower or "pkg_01" in lower else "all_eh"
            prop = AiProposal(
                proposal_id=f"prop-{uuid.uuid4().hex[:8]}",
                action_type="rebuild_packages",
                title=(
                    "Пересобрать пакет «Электрика»"
                    if target == "packages_only"
                    else "Пересобрать модель Старого дома и пакеты"
                ),
                summary_ru=("Пересборка встанет в очередь и начнётся, когда сервер свободен."),
                affected_domains=[
                    "D01_Architecture_Layout",
                    "D02_Electrical_Automation",
                ],
                red_zone=False,
                diffs=[
                    AiProposalDiff(
                        field="очередь пересборки",
                        target=target,
                        before="текущие файлы",
                        after="перевыпуск черновиков с QR",
                    )
                ],
                payload={"target": target},
            )
            proposals.append(self._store_proposal(prop))

        return proposals

    def forget_talk(self, principal: Principal, session_id: str) -> None:
        """Drop what the talk holds: the person starts anew."""
        with self._lock:
            self._talks.pop((principal.name, session_id), None)

    def _in_talk(
        self, principal: Principal, session_id: str | None, files: attached.Attached | None
    ) -> attached.Attached | None:
        """The files of this question with the ones attached earlier in the same talk.

        A person asks «а на другую линию?» without the photo: the talk still holds it. Kept
        in memory only, for `_TALK_S` after the last question, the latest `MAX_FILES`.
        """
        if not session_id or session_id == _NO_TALK:
            return files
        key, now = (principal.name, session_id), time.time()
        with self._lock:
            for old in [k for k, (at, _) in self._talks.items() if now - at > _TALK_S]:
                del self._talks[old]
            before = self._talks.get(key, (now, attached.Attached()))[1]
            if files is None and not (before.texts or before.pictures or before.papers):
                return None
            new = files or attached.Attached()
            names = {*new.texts, *(n for n, _ in new.pictures), *(n for n, _ in new.papers)}
            held = [
                *(("text", n, t) for n, t in before.texts.items() if n not in names),
                *(("picture", n, u) for n, u in before.pictures if n not in names),
                *(("paper", n, u) for n, u in before.papers if n not in names),
            ]
            room = max(0, attached.MAX_FILES - len(names))
            held = held[len(held) - room :] if room else []
            both = attached.Attached(
                texts={**{n: v for k, n, v in held if k == "text"}, **new.texts},
                pictures=[*((n, v) for k, n, v in held if k == "picture"), *new.pictures],
                papers=[*((n, v) for k, n, v in held if k == "paper"), *new.papers],
                notes=list(new.notes),
            )
            self._talks[key] = (now, both)
            while len(self._talks) > _TALKS:
                del self._talks[min(self._talks, key=lambda k: self._talks[k][0])]
        return both

    async def _try_llm_reply(
        self,
        request: AiChatRequest,
        principal: Principal,
        files: attached.Attached | None,
        on_step: Callable[[str], None] | None,
        channel: str = "",
    ) -> tuple[ai_worker.Work | None, str | None]:
        """The ИИ-ГИП's work on the question and, when it could not answer, the reason."""
        try:
            history = ai_worker.told([m.model_dump() for m in request.history[-10:]], self._cfg)
            work = await ai_worker.run(
                self._cfg,
                self.llm,
                principal,
                request.message,
                history=history,
                files=files.texts if files else None,
                pictures=files.pictures if files else None,
                papers=files.papers if files else None,
                task=f"assistant-{channel}" if channel else "assistant-chat",
                session_id=request.session_id,
                by=f"{section_draft.BY} (черновик по просьбе: {principal.name})",
                on_step=on_step,
                extra=_CHANNELS.get(channel, ""),
                metadata={"channel": channel} if channel else None,
            )
            return work, None
        except LlmUnavailable as exc:
            return None, str(exc)
        except Exception as exc:
            logger.exception("ИИ-ГИП could not answer")
            return None, (
                f"Шлюз моделей не ответил ({type(exc).__name__}). Вопрос остался без ответа: "
                "повторите его чуть позже."
            )

    async def chat(
        self,
        request: AiChatRequest,
        user: str | None = None,
        principal: Principal | None = None,
        files: attached.Attached | None = None,
        on_step: Callable[[str], None] | None = None,
        channel: str = "",
    ) -> AiChatResponse:
        """Answer at once from the portal's data; a deterministic edit proposal comes first.

        `channel` names where the answer goes when it is not a page (`telegram`): no card of
        a proposal can be shown there, and the answer is asked for in plain short lines.
        """
        who = principal or Principal(name=user or "anonymous", role="foreman")
        files = self._in_talk(who, request.session_id, files)
        proposals = self._detect_proposals(request.message) if not files and not channel else []
        work: ai_worker.Work | None = None
        unavailable: str | None = None
        provider = "gateway" if self.llm.gateway_ready else "local_only"
        model = self.llm.model_classes().get("work", "")

        # Skip the model when a deterministic edit proposal was matched cleanly
        if not proposals:
            work, unavailable = await self._try_llm_reply(request, who, files, on_step, channel)

        if work is not None and (work.text or work.returns):
            reply = work.text or "Правка подготовлена: она ниже."
            if work.cut_off:
                reply += "\n\nОтвет оборван на полуслове: спросите уже или по частям."
            llm_used = True
            model = work.model or model
        elif proposals:
            titles = ", ".join(f"«{p.title}»" for p in proposals)
            red_note = (
                " Внимание: затронута Красная зона — после монтажа обязательна приёмка "
                "лицензированным инженером."
                if any(p.red_zone for p in proposals)
                else ""
            )
            reply = (
                f"Подготовлена карточка правки {titles}. Проверьте таблицу «Было → Станет» "
                f"и затронутые домены, затем нажмите «Применить и обновить».{red_note}"
            )
            llm_used = False
        else:
            reply = unavailable or "Модель не дала ответа. Повторите вопрос."
            llm_used = False

        return AiChatResponse(
            reply=reply,
            provider=provider,
            model=model,
            proposals=proposals,
            llm_used=llm_used,
            looked=work.looked if work else [],
            returns=[AiKeptEdit(**r) for r in work.returns] if work else [],
            notes=list(files.notes) if files else [],
            kept=(
                [*files.texts, *(n for n, _ in files.pictures), *(n for n, _ in files.papers)]
                if files and request.session_id and request.session_id != _NO_TALK
                else []
            ),
            seconds=work.seconds if work else 0.0,
        )

    def _opening_issue(self, prop: AiProposal, principal: Principal) -> AiApplyResponse:
        """A size change from the talk becomes an issue with a proposal: the ГИП decides."""
        from karkas_ai.services.proposal_service import draft_opening_proposal

        p = prop.payload
        draft = draft_opening_proposal(
            self._cfg.repo_root,
            str(p["mark"]),
            p.get("width_mm"),
            p.get("height_mm"),
            p.get("sill_mm"),
        )
        changes = ", ".join(f"{c.label} {c.before:.0f} → {c.after:.0f} мм" for c in draft.changes)
        issue = issue_store.create_issue(
            self._cfg.wip_dir,
            principal,
            title=f"Изменить проём {draft.element_mark}: {changes}",
            description=f"Предложение из разговора с ИИ-ГИП. {p.get('note', '')}".strip(),
            location=IssueLocation(element_mark=draft.element_mark),
            ball="role:gip",
            affected_domains=list(prop.affected_domains),
            red_zone=prop.red_zone,
        )
        issue_store.add_proposal(
            self._cfg.wip_dir,
            issue.id,
            principal,
            element_mark=draft.element_mark,
            record_id=draft.record_id,
            changes=draft.changes,
            impacts=draft.impacts,
            red_zone_note=draft.red_zone_note,
            note="Подготовил ИИ-ГИП по разговору; размеры не менялись.",
        )
        with self._lock:
            self._proposals[prop.proposal_id] = prop.model_copy(update={"applied": True})
        number = issue_store.issue_number(issue.id)
        return AiApplyResponse(
            proposal_id=prop.proposal_id,
            applied=True,
            message=f"Создано замечание {number}: решение по проёму примет ГИП.",
            issue_id=issue.id,
        )

    def apply_proposal(
        self,
        proposal_id: str,
        confirm_base_geometry: bool = False,
        principal: Principal | None = None,
    ) -> AiApplyResponse:
        """Act on a proposal: a size change becomes an issue; others run as before."""
        prop = self._get_proposal(proposal_id)
        if prop is None:
            raise FileNotFoundError(f"AI proposal not found: {proposal_id}")
        if prop.action_type == "update_opening" and not prop.applied:
            return self._opening_issue(prop, principal or Principal(name="ГИП", role="gip"))
        if prop.applied:
            return AiApplyResponse(
                proposal_id=proposal_id,
                applied=True,
                message="Эта правка уже была применена ранее.",
            )

        diffs: list[dict[str, Any]] = []
        job = None
        rfc = None

        if prop.action_type == "update_circuit":
            d02_dir = self._cfg.wip_dir / "D02_Electrical_Automation"
            d02_dir.mkdir(parents=True, exist_ok=True)
            ov_path = d02_dir / "circuit_overrides.json"
            current: dict[str, dict[str, Any]] = {}
            if ov_path.is_file():
                try:
                    current = json.loads(ov_path.read_text(encoding="utf-8"))
                except ValueError:
                    current = {}
            cid = str(prop.payload["cid"])
            entry = dict(current.get(cid, {}))
            for k in ("power_w", "phase", "note"):
                if k in prop.payload:
                    entry[k] = prop.payload[k]
            current[cid] = entry
            ov_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            diffs = [d.model_dump() for d in prop.diffs]
            cfg = self._cfg
            job = self._jobs.enqueue(
                kind="rebuild_pkg01",
                title=f"Пересборка пакета «Электрика» после правки линии {cid}",
                fn=lambda cb: refresh_eh_derived_artifacts(
                    repo_root=cfg.repo_root,
                    freecad_cmd=cfg.freecad_cmd,
                    blender_cmd=cfg.blender_cmd,
                    status_base_url=cfg.status_base_url,
                    packages_only=True,
                    progress_cb=cb,
                    bump_versions=True,
                ),
            )
            msg = f"Линия {cid} обновлена. Пакет «Электрика» пересобирается."

        elif prop.action_type == "update_mep":
            d03_dir = self._cfg.wip_dir / "D03_MEP_HVAC_Plumbing"
            d03_dir.mkdir(parents=True, exist_ok=True)
            ov_path = d03_dir / "mep_overrides.json"
            current = {}
            if ov_path.is_file():
                try:
                    current = json.loads(ov_path.read_text(encoding="utf-8"))
                except ValueError:
                    current = {}
            for k in ("boiler_kw", "bkn_liters"):
                if k in prop.payload:
                    current[k] = prop.payload[k]
            ov_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            diffs = [d.model_dump() for d in prop.diffs]
            cfg = self._cfg
            job = self._jobs.enqueue(
                kind="rebuild_pkg02",
                title="Пересборка пакета «Отопление и вода» после правки котельной",
                fn=lambda cb: refresh_eh_derived_artifacts(
                    repo_root=cfg.repo_root,
                    freecad_cmd=cfg.freecad_cmd,
                    blender_cmd=cfg.blender_cmd,
                    status_base_url=cfg.status_base_url,
                    packages_only=True,
                    progress_cb=cb,
                    bump_versions=True,
                ),
            )
            msg = "Параметры котельной сохранены. Пакет «Отопление и вода» пересобирается."

        elif prop.action_type == "update_fabrication":
            d04_dir = self._cfg.wip_dir / "D04_Custom_Fabrication"
            d04_dir.mkdir(parents=True, exist_ok=True)
            ov_path = d04_dir / "fabrication_overrides.json"
            current = {}
            if ov_path.is_file():
                try:
                    current = json.loads(ov_path.read_text(encoding="utf-8"))
                except ValueError:
                    current = {}
            for k in ("kitchen_length_mm", "countertop_height_mm", "veranda_glazing_m2"):
                if k in prop.payload:
                    current[k] = prop.payload[k]
            ov_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            diffs = [d.model_dump() for d in prop.diffs]
            cfg = self._cfg
            job = self._jobs.enqueue(
                kind="rebuild_pkg03",
                title="Пересборка пакета «Изделия и мебель» после правки кухни КХ-1",
                fn=lambda cb: refresh_eh_derived_artifacts(
                    repo_root=cfg.repo_root,
                    freecad_cmd=cfg.freecad_cmd,
                    blender_cmd=cfg.blender_cmd,
                    status_base_url=cfg.status_base_url,
                    packages_only=True,
                    progress_cb=cb,
                    bump_versions=True,
                ),
            )
            msg = (
                "Параметры кухни сохранены. Файлы для цеха и пакет «Изделия и мебель» "
                "пересобираются."
            )

        elif prop.action_type == "create_rfc":
            rfc = create_rfc(
                wip_dir=self._cfg.wip_dir,
                title=str(prop.payload["title"]),
                description=str(prop.payload["description"]),
                origin_domain=prop.payload["origin_domain"],
                affected_domains=prop.payload["affected_domains"],
                red_zone=bool(prop.payload.get("red_zone", False)),
                author=str(prop.payload.get("author", "ИИ-ГИП (чат)")),
            )
            diffs = [d.model_dump() for d in prop.diffs]
            msg = "Замечание создано."

        elif prop.action_type == "rebuild_packages":
            packages_only = prop.payload.get("target") == "packages_only"
            cfg = self._cfg
            job = self._jobs.enqueue(
                kind="rebuild_eh" if not packages_only else "rebuild_pkg01",
                title=prop.title,
                resource="cpu" if packages_only else "gpu",
                fn=lambda cb: refresh_eh_derived_artifacts(
                    repo_root=cfg.repo_root,
                    freecad_cmd=cfg.freecad_cmd,
                    blender_cmd=cfg.blender_cmd,
                    status_base_url=cfg.status_base_url,
                    packages_only=packages_only,
                    progress_cb=cb,
                ),
            )
            msg = "Пересборка поставлена в фоновую очередь."
        else:
            raise ValueError(f"Unsupported proposal action: {prop.action_type}")

        with self._lock:
            self._proposals[proposal_id] = prop.model_copy(update={"applied": True})

        return AiApplyResponse(
            proposal_id=proposal_id,
            applied=True,
            message=msg,
            diffs=diffs,
            job=job,
            rfc=rfc,
        )
