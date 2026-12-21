"""The ИИ-ГИП's summary of a proposal: what accepting would change and the risks.

Prepared in the background when a proposal is made, from the issue, its discussion and the
trial recalculation (`proposal_service.proposal_effect`). It only explains: the figures come
from the calculation, the decision stays with the ГИП. An unavailable gateway leaves the
reason on the proposal and a «Повторить».
"""

from __future__ import annotations

import asyncio
import logging
import threading

from karkas_ai.config import Settings
from karkas_ai.models import IssueDetail, IssueProposal, ProposalEffect
from karkas_ai.services import ai_prompt, issue_store
from karkas_ai.services.llm_gateway import LlmGateway, LlmUnavailable
from karkas_ai.services.proposal_service import ProposalDraftError, proposal_effect

logger = logging.getLogger(__name__)

TASK = "proposal-summary"
MAX_TOKENS = 1000
INSTRUCTION = (
    "Подготовь сводку к предложению «было → станет» для ГИПа: не больше 8 предложений. "
    "Что изменится на объекте и в документах, если принять; какие есть риски и что "
    "проверить до решения. Цифры бери только из расчёта ниже, свои не придумывай. "
    "Если нужна подпись инженера, скажи об этом прямо. Не принимай решение за ГИПа."
)

_working: set[int] = set()
_jobs: set[asyncio.Task[None]] = set()
# Notified whenever a run ends: anyone may wait for a proposal without polling.
_ended = threading.Condition()


def _finished(proposal_id: int) -> None:
    with _ended:
        _working.discard(proposal_id)
        _ended.notify_all()


def wait_until_done(proposal_id: int, timeout_s: float) -> bool:
    """Block (in a thread other than the server's loop) until the run for this proposal
    ends; False if it still runs after `timeout_s`."""
    with _ended:
        return _ended.wait_for(lambda: proposal_id not in _working, timeout_s)


def is_working(proposal_id: int) -> bool:
    return proposal_id in _working


def working_now() -> frozenset[int]:
    """The proposals being summarised at this moment: take it before reading an issue."""
    return frozenset(_working)


def with_working(issue: IssueDetail, working: frozenset[int] | None = None) -> IssueDetail:
    """Mark the proposals whose summary is being prepared.

    A reader passes ``working`` taken before it read the issue: a summary that ends during
    the read is still reported as working, so «not working» always comes with what the
    summary left (its text or the reason it waits).
    """
    busy = working_now() if working is None else working
    if not any(p.id in busy for p in issue.proposals):
        return issue
    proposals = [p.model_copy(update={"ai_summary_working": p.id in busy}) for p in issue.proposals]
    return issue.model_copy(update={"proposals": proposals})


def _money(value: float | None) -> str:
    if value is None:
        return "не посчитано"
    sign = "+" if value > 0 else "−" if value < 0 else "±"
    return f"{sign}{abs(value):,.0f} $".replace(",", " ")


def build_context(issue: IssueDetail, proposal: IssueProposal, effect: ProposalEffect) -> str:
    changes = "; ".join(f"{c.label} {c.before:.0f} → {c.after:.0f} мм" for c in proposal.changes)
    lines = [
        f"Замечание {issue.number}: {issue.title}",
        f"Описание: {issue.description or 'нет'}",
        f"Элемент: {effect.element_label}; размер сейчас {effect.size_now} "
        f"({effect.size_source.lower()}).",
        f"Предложение ({proposal.author_name}): {changes}.",
    ]
    if proposal.note:
        lines.append(f"Почему: {proposal.note}")
    lines.append("Что изменится (расчёт):")
    lines += [f"- {r.what} [{r.domain}]: {r.effect}" for r in effect.rows]
    lines.append(
        f"Смета: {_money(effect.budget_delta_usd)} по строкам, "
        f"{_money(effect.budget_delta_with_reserve_usd)} с резервом ({effect.budget_basis})."
    )
    lines.append(f"Срок: {effect.schedule_note}.")
    if proposal.red_zone_note:
        lines.append(f"Предупреждение: {proposal.red_zone_note}")
    talk = [e for e in issue.events if e.kind == "comment" and e.body][-8:]
    if talk:
        lines.append("Переписка:")
        lines += [f"- {e.author_name}: {e.body[:400]}" for e in talk]
    return "\n".join(lines)


async def run(cfg: Settings, gateway: LlmGateway, issue_id: int, proposal_id: int) -> None:
    _working.add(proposal_id)
    wip = cfg.wip_dir
    try:
        issue = await asyncio.to_thread(issue_store.get_issue, wip, issue_id)
        proposal = next((p for p in issue.proposals if p.id == proposal_id), None)
        if proposal is None or proposal.status != "pending":
            return
        try:
            effect = await asyncio.to_thread(
                proposal_effect, cfg.repo_root, proposal, issue.affected_domains, issue.red_zone
            )
        except ProposalDraftError as exc:
            await asyncio.to_thread(
                issue_store.set_proposal_summary, wip, issue_id, proposal_id, wait=str(exc)
            )
            return
        prompt = await ai_prompt.system_prompt(cfg)
        messages = [
            {"role": "system", "content": prompt.text},
            {
                "role": "user",
                "content": f"{INSTRUCTION}\n\n{build_context(issue, proposal, effect)}",
            },
        ]
        try:
            result = await gateway.complete(
                "work",
                messages,
                task=TASK,
                user=proposal.author_name,
                session_id=f"issue-{issue_id}",
                max_tokens=MAX_TOKENS,
                metadata={
                    "issue_id": issue_id,
                    "proposal_id": proposal_id,
                    "prompt_name": ai_prompt.PROMPT_NAME,
                    "prompt_version": prompt.version,
                },
            )
        except LlmUnavailable as exc:
            wait = f"{exc} Сводка не готова: повторите, когда шлюз ответит."
            await asyncio.to_thread(
                issue_store.set_proposal_summary, wip, issue_id, proposal_id, wait=wait
            )
            return
        except Exception as exc:  # the model's error: nothing changes, the reason is shown
            logger.warning("Proposal summary %s failed: %s", proposal_id, type(exc).__name__)
            wait = f"Шлюз моделей не ответил ({type(exc).__name__}). Повторите позже."
            await asyncio.to_thread(
                issue_store.set_proposal_summary, wip, issue_id, proposal_id, wait=wait
            )
            return
        text = result.text.strip()
        await asyncio.to_thread(
            issue_store.set_proposal_summary,
            wip,
            issue_id,
            proposal_id,
            text=text,
            wait="" if text else "Модель вернула пустой ответ. Повторите.",
            trace_id=result.trace_id,
        )
    except Exception:
        logger.exception("Proposal summary %s crashed", proposal_id)
    finally:
        _finished(proposal_id)


def start(cfg: Settings, gateway: LlmGateway, issue_id: int, proposal_id: int) -> None:
    """Prepare the summary in the background on the server's loop (gateway limits apply)."""
    if proposal_id in _working:
        return
    _working.add(proposal_id)
    job = asyncio.get_running_loop().create_task(run(cfg, gateway, issue_id, proposal_id))
    _jobs.add(job)
    job.add_done_callback(_jobs.discard)
